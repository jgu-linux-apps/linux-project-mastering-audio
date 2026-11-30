"""Decision engine: which findings are real, worth it, which existing processor, how much – or nothing.

Rules
1. Only findings with status needs_action are candidates; detected (harmless) and unsafe are never acted on.
2. Defects (DC, inverted channel, clipped peaks, clicks, rumble, out-of-phase bass, L/R imbalance) are fixed
   with the existing bounded fixes – they are errors, not character.
3. Tone (EQ) is touched only when: the material classification is trusted (not cautious), the finding is
   persistent (confidence), the move does not break the preset's character (LOCKS), and the zone's EQ budget
   is not used up. Intensity = Doctor's bounded move × (0.5 + 0.5 × confidence). Moves < MIN_DB are dropped –
   SMART never changes the sound just to straighten a curve.
4. Dynamics are never "fixed" (compression is a choice; over-compression cannot be undone) – reported.
5. Presets that are a deliberate sound (manual, sample) get no automatic tonal/dynamic changes at all.
6. A file with no approved decision is a valid result: "nothing to change".
"""
from .. import refmatch as RM
from .types import Proposal

EQ_BUDGET = 2.5          # dB – total |EQ| per zone for one file, whatever module asks for it
MIN_DB = 0.5             # smaller moves are inaudible – not worth a change
DEFECT_CONF = 0.5        # a defect fix needs at least this confidence
TONE_CONF = 0.6          # a tonal fix needs at least this confidence (persistence × classification)

# preset / mastering style -> character lock set (refmatch.LOCKS: (zone, +1 = no boost, -1 = no cut))
CHARACTER = {"warm": "warm", "lofi": "lofi", "rap": "rap", "punch": "punch", "vintage": "vintage",
             "rnb": "warm", "acoustic": None, "studio": None, "radio": None, "space": None, "pop": None,
             "podcast": None, "autotune": None, "gentle": None, "modern": None, "off": None, "smart": None}
HANDS_OFF = ("manual", "sample", "raw")
DEFECT_ACTIONS = {"dc": ("dc", 1.0), "polarity": ("polarity", 1.0), "clip": ("declip", 1.0)}


def locks_for(preset):
    return dict(RM.LOCKS.get(CHARACTER.get(preset or "", None) or "", []))


def _eq_of(f):
    fx = (f.evidence or {}).get("fix") or {}
    eq = fx.get("eq") or []
    return eq[0] if eq else None


def plan(result, material, preset=None):
    """Adds Proposals + Decisions to result (SmartResult). Returns result. Nothing is applied here."""
    locks = locks_for(preset)
    used = {}
    hands_off = preset in HANDS_OFF
    for f in list(result.findings):
        if f.status != "needs_action":
            continue
        fx = (f.evidence or {}).get("fix") or {}
        # ---- defects
        if f.source == "repair":
            p = result.propose("repair", "repair", amount=1, confidence=f.confidence, finding=f.key,
                               reason="dec_repair")
            ok = f.confidence >= DEFECT_CONF
            result.decide(p, "needs_action" if ok else "skipped", "dec_defect" if ok else "dec_low_conf")
            continue
        if f.key in DEFECT_ACTIONS or (fx and not fx.get("eq")):
            act, amt = DEFECT_ACTIONS.get(f.key, (None, 1.0))
            if act is None:
                k, v = next(iter(fx.items()))
                act, amt = k, (1.0 if v is True else float(v))
            p = result.propose(act, f.source, amount=amt, confidence=f.confidence, finding=f.key, zone=f.zone,
                               reason="dec_defect")
            ok = f.confidence >= DEFECT_CONF
            result.decide(p, "needs_action" if ok else "skipped", "dec_defect" if ok else "dec_low_conf")
            continue
        # ---- tone
        eq = _eq_of(f)
        if eq is None:
            # e.g. a warning that needs the user (no safe processor) – keep it visible, do not act
            f.mark("skipped", "dec_no_processor")
            continue
        kind, f0, g, q = eq
        gain = float(g) * (0.5 + 0.5 * f.confidence)
        p = result.propose("eq", f.source, amount=round(gain, 2), zone=f.zone, freq=f0, q=q,
                           confidence=f.confidence, finding=f.key, reason="dec_tone")
        direction = 1 if gain > 0 else -1
        if hands_off:
            result.decide(p, "skipped", "dec_preset_hands_off")
        elif material.cautious:
            result.decide(p, "skipped", "dec_uncertain_material")
        elif f.confidence < TONE_CONF:
            result.decide(p, "skipped", "dec_low_conf")
        elif (f.zone, direction) in locks.items() or locks.get(f.zone) == direction:
            result.decide(p, "skipped", "dec_character_lock")
        else:
            left = EQ_BUDGET - used.get(f.zone, 0.0)
            amt = max(-left, min(left, gain))
            if abs(amt) < MIN_DB:
                result.decide(p, "skipped", "dec_budget" if left < EQ_BUDGET else "dec_too_small")
            else:
                used[f.zone] = used.get(f.zone, 0.0) + abs(amt)
                result.decide(p, "needs_action", "dec_tone", applied_amount=round(amt, 2))
    return result


def approved(result):
    return [d for d in result.decisions if d.status == "needs_action"]


def recipe(result):
    """Approved decisions -> doctor.apply_fixes recipe (+ 'repair': True for cleanup.repair_audio)."""
    r = result.to_recipe(statuses=("needs_action", "corrected"))
    if any(d.proposal.action == "repair" for d in approved(result)):
        r["repair"] = True
    return r


def external(result, proposals, preset=None, material=None):
    """Other modules (Smart Album, Reference Matching, Smart Vocal) hand in their own EQ wishes; they share the
    same per-zone budget and locks, so two modules never correct the same difference twice."""
    locks = locks_for(preset)
    used = {}
    for d in approved(result):
        if d.proposal.action == "eq":
            used[d.proposal.zone] = used.get(d.proposal.zone, 0.0) + abs(d.applied_amount or d.proposal.amount)
    out = []
    for p in proposals:
        p = p if isinstance(p, Proposal) else Proposal(**p)
        result.proposals.append(p)
        if p.action != "eq":
            out.append(result.decide(p, "needs_action", "dec_external"))
            continue
        direction = 1 if p.amount > 0 else -1
        if material is not None and material.cautious:
            out.append(result.decide(p, "skipped", "dec_uncertain_material"))
            continue
        if locks.get(p.zone) == direction:
            out.append(result.decide(p, "skipped", "dec_character_lock"))
            continue
        left = EQ_BUDGET - used.get(p.zone, 0.0)
        amt = max(-left, min(left, p.amount))
        if abs(amt) < MIN_DB:
            out.append(result.decide(p, "skipped", "dec_budget"))
            continue
        used[p.zone] = used.get(p.zone, 0.0) + abs(amt)
        out.append(result.decide(p, "needs_action", "dec_external", applied_amount=round(amt, 2)))
    return out
