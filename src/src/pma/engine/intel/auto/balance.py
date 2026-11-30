"""Lead vocal vs ad-libs balance (0.29 stage 6) – roles of the vocal tracks and level proposals, NO DSP.

What is measured is what the user hears in VOCALS: each track's playback files (dry + effect at its FX amount,
offset and edits already applied) at its current volume. Per 100 ms frame -> level envelope.
  active frames  – louder than (track's loudest frame − 30 dB) and > −60 dBFS (pauses do not count)
  level          – power mean of the active frames (not peaks)
  coverage       – share of the project's time in which the track is active
  phrases        – lengths of the active runs (ad-libs: short interjections; lead: long verses)
Roles (audio first, names only as a hint – a name that contradicts the audio makes the role uncertain):
  lead     – the track with the largest coverage (≥ 15 % of the project)
  lead2    – similar coverage (≥ 60 % of the lead's) and long phrases, NOT a copy of the lead's envelope
  double   – envelope follows the lead (correlation ≥ 0.7) with a similar coverage
  adlib    – little coverage (≤ 35 % of the lead's) and short phrases (median ≤ 2 s)
  backing  – in between (≤ 60 % coverage), longer phrases
  unknown  – anything else, or contradicting name -> SMART AUTO never changes it
Doubles keep their own proportion to the lead (they thicken it) – SMART AUTO never lowers them; in ASSISTED the user
may set another proportion. Lead level = lead + lead2 only.
Balance rule (a mixing default, not an absolute): every supporting track ≥ 6 dB below the lead level, and the
supporting tracks TOGETHER (where they overlap the lead) ≥ 3 dB below it. Only supporting tracks are lowered
(the lead is never raised), at most 12 dB, never below lead − 20 dB (must stay audible), 0.5 dB steps; a change
< 1 dB is not worth it. Locked tracks keep their level (counted in the group). The result is re-measured.
"""
import re

import numpy as np
import soundfile as sf

HOP_S = 0.1
SUPPORT = ("adlib", "backing")              # doubles are part of the lead sound – never lowered by the ad-lib rule
TARGET_EACH = 6.0
TARGET_GROUP = 3.0
MAX_CUT = 12.0
FLOOR = 20.0
MIN_CHANGE = 1.0
NAME_HINTS = (("chorus", r"(^|[^a-z])ref([^a-z]|$)|refren|chorus|hook"),   # a chorus is lead material, not backing
              ("adlib", r"ad.?lib|dopow|wstawk|okrzyk|shout|hype"), ("double", r"dubl|double|dbl"),
              ("backing", r"back(ing)?.?voc|chor|chórk|harm"), ("lead", r"lead|main|g[łl][oó]wn|rap\b|zwrotk|vox"))


def _env(dry, wet, fxg):
    """Linear power per HOP_S frame of dry + wet·fxg (mono), read in blocks (O(1) memory)."""
    info = sf.info(dry)
    hop = max(1, int(info.samplerate * HOP_S))
    out = []
    wf = sf.SoundFile(wet) if wet and fxg > 0 else None
    try:
        for blk in sf.blocks(dry, blocksize=hop * 64, dtype="float32", always_2d=True):
            m = blk.mean(axis=1)
            if wf is not None:
                w = wf.read(len(blk), dtype="float32", always_2d=True)
                if len(w):
                    m[:len(w)] += w.mean(axis=1)[:len(m)] * fxg
            n = len(m) // hop
            if n:
                out.append((m[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    finally:
        if wf is not None:
            wf.close()
    return (np.concatenate(out) if out else np.zeros(1)).astype(np.float64)


def _db(p):
    return 10 * np.log10(np.maximum(p, 1e-12))


def _runs(mask):
    r, n = [], 0
    for v in mask:
        if v:
            n += 1
        elif n:
            r.append(n)
            n = 0
    if n:
        r.append(n)
    return r


def _hint(name):
    low = (name or "").lower()
    for role, rx in NAME_HINTS:
        if re.search(rx, low):
            return role
    return None


def measure(tracks):
    """tracks: [dict(name, dry, wet, fx_gain, volume_db)] -> per-track envelopes (power incl. volume) + stats."""
    envs = []
    for t in tracks:
        p = _env(t["dry"], t.get("wet"), float(t.get("fx_gain", 0.0))) * 10 ** (float(t.get("volume_db", 0.0)) / 10)
        envs.append(p)
    n = max(len(e) for e in envs)
    envs = [np.pad(e, (0, n - len(e))) for e in envs]
    stats = []
    for e in envs:
        d = _db(e)
        act = d > max(float(d.max()) - 30.0, -60.0)
        lvl = float(_db(e[act].mean())) if act.any() else -120.0
        runs = [r * HOP_S for r in _runs(act)]
        stats.append(dict(active=act, level=lvl, coverage=float(act.sum() / n), phrase=float(np.median(runs)) if runs else 0.0))
    return envs, stats


def classify(names, envs, stats, manual=None):
    """-> [dict(role, certain, why)]. manual: {index: role} set by the user = final."""
    k = len(names)
    out = [dict(role="unknown", certain=False, why="bal_why_none") for _ in range(k)]
    if not k:
        return out
    lead = max(range(k), key=lambda i: (stats[i]["coverage"], stats[i]["level"]))
    if stats[lead]["coverage"] < 0.15:
        for i in range(k):
            out[i]["why"] = "bal_why_no_lead"
        return out
    lc = stats[lead]["coverage"]
    le = envs[lead]
    out[lead] = dict(role="lead", certain=True, why="bal_why_lead")
    for i in range(k):
        if i == lead:
            continue
        s = stats[i]
        both = s["active"] | stats[lead]["active"]
        corr = float(np.corrcoef(_db(envs[i][both]), _db(le[both]))[0, 1]) if both.sum() > 20 else 0.0
        cov = s["coverage"] / lc if lc else 0.0
        if corr >= 0.7 and cov >= 0.5:
            role, why = "double", "bal_why_double"
        elif cov >= 0.6 and s["phrase"] >= 1.5:
            role, why = "lead2", "bal_why_lead2"
        elif cov <= 0.35 and s["phrase"] <= 2.0:
            role, why = "adlib", "bal_why_adlib"
        elif cov <= 0.6:
            role, why = "backing", "bal_why_backing"
        else:
            role, why = "unknown", "bal_why_unclear"
        hint = _hint(names[i])
        certain = role != "unknown"
        if hint and role != "unknown":
            agree = hint == role or (hint in ("lead", "chorus") and role in ("lead2", "double")) or \
                (hint in ("adlib", "backing") and role in ("adlib", "backing"))
            if not agree:
                certain, why = False, "bal_why_name_conflict"
        out[i] = dict(role=role, certain=certain, why=why, corr=round(corr, 2), cov=round(cov, 2))
    # 0.29 stage 7 audit: a double of ANOTHER lead-like track (second lead, chorus) or a layer of a sung stack is
    # part of that sound, not an ad-lib – it must never fall under the ad-lib / backing rule.
    def _corr(i, j):
        both = stats[i]["active"] | stats[j]["active"]
        return float(np.corrcoef(_db(envs[i][both]), _db(envs[j][both]))[0, 1]) if both.sum() > 20 else 0.0
    for i in range(k):
        if out[i]["role"] not in SUPPORT:
            continue
        ci = stats[i]["coverage"]
        for j in range(k):
            if j == i or j == lead:
                continue
            cj = stats[j]["coverage"]
            if not ci or not cj:
                continue
            ratio = ci / cj
            if out[j]["role"] in ("lead2", "double") and ratio >= 0.5 and _corr(i, j) >= 0.7:
                out[i].update(role="double", why="bal_why_double_of")
                break
            if out[j]["role"] in SUPPORT + ("double",) and 0.5 <= ratio <= 2.0 and min(ci, cj) >= 0.08 * lc \
                    and min(stats[i]["phrase"], stats[j]["phrase"]) >= 1.5 and _corr(i, j) >= 0.8:   # phrases, not shouts
                out[i].update(role="double", why="bal_why_layer")
                break
    for i, r in (manual or {}).items():
        if 0 <= i < k and r:
            out[i] = dict(role=r, certain=True, why="bal_why_manual")
    return out


def _group_level(envs, stats, idx, gains_db, lead_act):
    """Level (dB) of the supporting tracks summed, in the frames where they overlap the lead."""
    if not idx:
        return None, 0
    g = sum(envs[i] * 10 ** (-gains_db.get(i, 0.0) / 10) for i in idx)
    act = np.zeros_like(lead_act)
    for i in idx:
        act |= stats[i]["active"]
    ov = act & lead_act
    if ov.sum() < 5:
        return None, int(ov.sum())
    return float(_db(g[ov].mean())), int(ov.sum())


def plan(tracks, manual_roles=None, fixed=None):
    """Pool job. tracks: [dict(name, dry, wet, fx_gain, volume_db, locked)]. -> JSON-safe dict:
    roles, lead level, per track (role, certain, level before, proposed cut dB, level after, reason),
    group before/after, verified (re-measured hierarchy), nothing (balance already fine)."""
    names = [t["name"] for t in tracks]
    envs, stats = measure(tracks)
    roles = classify(names, envs, stats, manual_roles)
    leads = [i for i, r in enumerate(roles) if r["role"] in ("lead", "lead2")]
    out = dict(tracks=[], lead_level=None, group_before=None, group_after=None, verified=False, nothing=True,
               reason="bal_r_none")
    if not leads:
        for i, r in enumerate(roles):
            out["tracks"].append(dict(name=names[i], role=r["role"], certain=r["certain"], why=r["why"],
                                      level=round(stats[i]["level"], 1), cut=0.0, after=round(stats[i]["level"], 1),
                                      reason="bal_skip_no_lead"))
        out["reason"] = "bal_r_no_lead"
        return out
    lead_p = sum(envs[i] for i in leads)
    lead_act = np.zeros_like(stats[leads[0]]["active"])
    for i in leads:
        lead_act |= stats[i]["active"]
    L = float(_db(lead_p[lead_act].mean()))
    out["lead_level"] = round(L, 1)
    sup = [i for i, r in enumerate(roles) if r["role"] in SUPPORT and r["certain"]]
    movable = [i for i in sup if not tracks[i].get("locked")]
    cut = {}
    if fixed is not None:                                   # ASSISTED: the user's values (name -> dB, None = rejected)
        movable = movable + [i for i, r in enumerate(roles) if r["role"] == "double" and not tracks[i].get("locked")
                             and fixed.get(names[i])]          # the user's own proportion for a double
        for i in movable:
            v = fixed.get(names[i], 0.0)
            cut[i] = 0.0 if v is None else max(0.0, min(MAX_CUT, float(v)))
        movable_calc = []
    else:
        movable_calc = movable
    for i in movable_calc:                                  # each supporting track: ≥ 6 dB under the lead
        cut[i] = max(0.0, stats[i]["level"] - (L - TARGET_EACH))
    gb, _n = _group_level(envs, stats, sup, {}, lead_act)
    out["group_before"] = None if gb is None else round(gb - L, 1)
    for _ in range(3):                                      # all supporting tracks together ≥ 3 dB under it
        ga, _n = _group_level(envs, stats, sup, cut, lead_act)
        if ga is None or ga <= L - TARGET_GROUP + 0.05 or not movable_calc:
            break
        extra = ga - (L - TARGET_GROUP)
        for i in movable_calc:
            if stats[i]["active"].any() and (stats[i]["active"] & lead_act).any():
                cut[i] = cut.get(i, 0.0) + extra
    for i in movable_calc:                                  # limits: ≤ 12 dB, stay audible, 0.5 dB steps
        c = min(cut.get(i, 0.0), MAX_CUT, max(0.0, stats[i]["level"] - (L - FLOOR)))
        c = round(c * 2) / 2
        cut[i] = c if c >= MIN_CHANGE else 0.0
    ga, _n = _group_level(envs, stats, sup, cut, lead_act)
    out["group_after"] = None if ga is None else round(ga - L, 1)
    for i, r in enumerate(roles):
        c = cut.get(i, 0.0)
        if r["role"] in ("lead", "lead2"):
            reason = "bal_keep_lead"
        elif r["role"] == "double":
            reason = "bal_cut" if c > 0 else "bal_keep_double"
        elif not r["certain"]:
            reason = "bal_skip_uncertain"
        elif tracks[i].get("locked"):
            reason = "bal_skip_locked"
        elif fixed is not None and fixed.get(names[i], 0.0) is None:
            reason = "bal_rejected"
        elif c > 0:
            reason = "bal_cut"
        else:
            reason = "bal_ok_already"
        out["tracks"].append(dict(name=names[i], role=r["role"], certain=r["certain"], why=r["why"],
                                  level=round(stats[i]["level"], 1), rel=round(stats[i]["level"] - L, 1), cut=c,
                                  after=round(stats[i]["level"] - c, 1), rel_after=round(stats[i]["level"] - c - L, 1),
                                  reason=reason, coverage=round(stats[i]["coverage"], 3)))
    out["nothing"] = not any(t["cut"] > 0 for t in out["tracks"])
    out.update(verify(out))
    return out


def verify(p):
    """Re-check the proposal (or the user's edited values) on the measured levels: every certain supporting
    track ≥ 6 dB under the lead (or locked / at the floor), the group ≥ 3 dB under it where it overlaps."""
    bad = []
    for t in p["tracks"]:
        if t["role"] in SUPPORT and t["certain"] and t["reason"] not in ("bal_skip_locked", "bal_rejected"):
            if t.get("rel_after", 0) > -TARGET_EACH + 0.5 and t["cut"] < MAX_CUT and t["rel_after"] > -FLOOR + 0.5:
                bad.append(t["name"])
    g = p.get("group_after")
    group_ok = g is None or g <= -TARGET_GROUP + 0.5
    ok = not bad and group_ok
    return dict(verified=ok, reason="bal_r_ok" if ok else ("bal_r_partial" if not p["nothing"] else "bal_r_still"),
                still=bad, group_ok=group_ok)


