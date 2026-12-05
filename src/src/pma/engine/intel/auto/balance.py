"""Lead vocal vs ad-libs balance (0.29 stage 6) – roles of the vocal tracks and level proposals, NO DSP.

What is measured is what the user hears in VOCALS: each track's playback files (dry + effect at its FX amount,
offset and edits already applied) at its current volume. Per 100 ms frame -> level envelope.
  active frames  – louder than (track's loudest frame − 30 dB) and > −60 dBFS (pauses do not count)
  level          – power mean of the active frames (not peaks)
  coverage       – share of the project's time in which the track is active
  phrases        – lengths of the active runs (ad-libs: short interjections; lead: long verses)
Roles (1.1.0; audio first, names only as a hint – a name that contradicts the audio makes the role uncertain):
  lead     – LEAD_PRIMARY: the most lead-like track = present ≥ 15 % AND mostly long phrases (≥ 50 % of its singing
             in runs ≥ 2 s). Coverage alone never makes a lead: a dense ad-lib track may sing the whole song.
             Another track present about as much, neither lead-like nor clearly short interjections -> the lead is
             UNCERTAIN and nothing is lowered against it.
  lead2    – LEAD_SECONDARY: similar coverage (≥ 60 % of the lead's) and long phrases, not a copy of the lead
  double   – envelope follows a lead (correlation ≥ 0.7) with a similar coverage
  adlib    – little coverage (≤ 35 %) and short phrases; MORE coverage with clearly short phrases = "probable"
  backing  – in between (≤ 60 % coverage), longer phrases
  chorus   – CHORUS: named as chorus / hook / chórki – its own role, never lowered automatically
  unknown  – UNCERTAIN: anything else -> SMART AUTO never changes it
Confidence per track: certain (safe for SMART AUTO) | probable | uncertain – only "certain" supporting tracks are
lowered. User roles ({track id: role}, never list positions) are final and replace the automatic choice; any user
lead replaces the automatic lead set (several leads are fine – all of them form the lead level).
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
LONG_RUN = 2.0                              # a phrase this long counts as "sung in long runs"
CERTAIN, PROBABLE, UNCERTAIN = "certain", "probable", "uncertain"
ROLES = dict(LEAD_PRIMARY="lead", LEAD_SECONDARY="lead2", DOUBLE="double", ADLIB="adlib", BACKING="backing",
             CHORUS="chorus", UNCERTAIN="unknown")       # public role names (1.1.0) -> internal names used since 0.29
PUBLIC = {v: k for k, v in ROLES.items()}
NAME_HINTS = (("chorus", r"(^|[^a-z])ref([^a-z]|$)|refren|chorus|hook|ch[óo]rk"),   # a chorus is lead material, not backing
              ("adlib", r"ad.?lib|dopow|wstawk|okrzyk|shout|hype"), ("double", r"dubl|double|dbl"),
              ("backing", r"back(ing)?.?voc|chor|harm"), ("lead", r"lead|main|g[łl][oó]wn|rap\b|zwrotk|vox"))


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
        tot = sum(runs)
        stats.append(dict(active=act, level=lvl, coverage=float(act.sum() / n), phrase=float(np.median(runs)) if runs else 0.0,
                          long_share=float(sum(r for r in runs if r >= LONG_RUN) / tot) if tot else 0.0))
    return envs, stats


def norm_role(r):
    """Public (LEAD_PRIMARY …) or internal (lead …) role name -> internal name, None when unknown."""
    if not r:
        return None
    r = str(r)
    return ROLES.get(r.upper()) or (r if r in PUBLIC else None)


def _corr_ij(envs, stats, i, j):
    both = stats[i]["active"] | stats[j]["active"]
    return float(np.corrcoef(_db(envs[i][both]), _db(envs[j][both]))[0, 1]) if both.sum() > 20 else 0.0


def _lead_like(s):
    """Lead evidence from the STRUCTURE of the singing, not from its length alone: enough presence AND mostly long
    phrases. A dense ad-lib track can be present the whole song – its phrases stay short."""
    return s["coverage"] >= 0.15 and s["phrase"] >= 1.5 and s["long_share"] >= 0.5


def _short(s):
    """Clearly interjections: short median phrase and almost nothing sung in long runs."""
    return s["phrase"] <= 1.0 and s["long_share"] <= 0.25


def classify_ex(names, envs, stats, manual=None, ids=None):
    """-> (roles, info). roles: [dict(role, confidence, certain, why, source, …)], info: lead set and how sure it is.
    manual: {track id: role} set by the user = final (ids default to names; never list positions).
    confidence: certain (safe for SMART AUTO) | probable (likely, but not enough for an automatic change) |
    uncertain. certain == (confidence == "certain")."""
    k = len(names)
    ids = list(ids) if ids else list(names)
    man = {}
    for i in range(k):
        if manual and ids[i] in manual:
            r = norm_role(manual[ids[i]])
            if r:
                man[i] = r
    out = [dict(role="unknown", confidence=UNCERTAIN, certain=False, why="bal_why_none", source="smart")
           for _ in range(k)]
    info = dict(leads=[], primary=None, lead_confidence=UNCERTAIN, lead_source="smart", ambiguous=[])
    if not k:
        return out, info
    free = [i for i in range(k) if i not in man]
    user_leads = [i for i, r in man.items() if r in ("lead", "lead2")]

    def finish():
        for i, r in man.items():
            out[i] = dict(role=r, confidence=CERTAIN if r != "unknown" else UNCERTAIN, certain=r != "unknown",
                          why="bal_why_manual", source="user")
        for r in out:
            r["certain"] = r["confidence"] == CERTAIN
        conf_need = [i for i in free if out[i]["confidence"] != CERTAIN]
        if info["lead_confidence"] != CERTAIN:
            conf_need = sorted(set(conf_need) | {i for i in info["leads"] if i in free})
        info["needs_confirm"] = conf_need
        info["ask"] = info["lead_confidence"] != CERTAIN or bool(conf_need)
        return out, info

    if user_leads:
        primary = max(user_leads, key=lambda i: (stats[i]["coverage"], stats[i]["level"]))
        info.update(leads=sorted(user_leads), primary=primary, lead_confidence=CERTAIN, lead_source="user")
    else:
        cand = [i for i in free if _lead_like(stats[i])]
        if not cand:
            for i in free:
                out[i]["why"] = "bal_why_no_lead"
            return finish()
        primary = max(cand, key=lambda i: (round(stats[i]["coverage"] * stats[i]["long_share"], 2),
                                            round(stats[i]["level"] * 2) / 2, -i))   # near-ties: stable choice
        lc0 = stats[primary]["coverage"]
        lconf, lwhy = CERTAIN, "bal_why_lead"
        if lc0 < 0.25:
            lconf = PROBABLE
        if _hint(names[primary]) in ("adlib", "backing"):
            lconf, lwhy = PROBABLE, "bal_why_lead_name"
        for i in free:                     # another track present about as much, NOT clearly ad-libs, NOT lead-like
            if i == primary:
                continue
            s = stats[i]
            cov = s["coverage"] / lc0
            if cov < 0.6 or _short(s) or (i in cand) or (_corr_ij(envs, stats, i, primary) >= 0.7 and cov >= 0.5):
                continue
            info["ambiguous"].append(i)
        if info["ambiguous"]:
            lconf, lwhy = UNCERTAIN, "bal_why_lead_unsure"
        out[primary] = dict(role="lead", confidence=lconf, why=lwhy, source="smart")
        info.update(primary=primary, leads=[primary], lead_confidence=lconf)
    lead = info["primary"]
    lc = stats[lead]["coverage"]
    le = envs[lead]
    for i in free:
        if i == lead:
            continue
        s = stats[i]
        both = s["active"] | stats[lead]["active"]
        corr = float(np.corrcoef(_db(envs[i][both]), _db(le[both]))[0, 1]) if both.sum() > 20 else 0.0
        cov = s["coverage"] / lc if lc else 0.0
        conf = CERTAIN
        if corr >= 0.7 and cov >= 0.5:
            role, why = "double", "bal_why_double"
        elif cov >= 0.6 and s["phrase"] >= 1.5:
            role, why = "lead2", "bal_why_lead2"
        elif cov <= 0.35 and s["phrase"] <= 2.0:
            role, why = "adlib", "bal_why_adlib"
        elif s["phrase"] <= 2.0 and _short(s):           # ad-libs present a lot (a whole verse / the whole song)
            role, why, conf = "adlib", "bal_why_dense_adlib", PROBABLE
        elif cov <= 0.6:
            role, why = "backing", "bal_why_backing"
        else:
            role, why, conf = "unknown", "bal_why_unclear", UNCERTAIN
        hint = _hint(names[i])
        if hint == "chorus":                                   # chorus / hook parts: own role, never lowered
            role, why = "chorus", "bal_why_chorus"
            conf = CERTAIN if out_role_sung(role, s) else PROBABLE
        elif hint and role != "unknown":
            agree = hint == role or (hint == "lead" and role in ("lead2", "double")) or \
                (hint in ("adlib", "backing") and role in ("adlib", "backing"))
            if not agree:
                conf, why = UNCERTAIN, "bal_why_name_conflict"
            elif conf == PROBABLE and hint == role:            # audio AND name say the same -> enough
                conf = CERTAIN
        out[i] = dict(role=role, confidence=conf, why=why, source="smart", corr=round(corr, 2), cov=round(cov, 2))
        if role in ("lead", "lead2") and i not in info["leads"]:
            info["leads"].append(i)
    # 0.29 stage 7 audit: a double of ANOTHER lead-like track (second lead, chorus) or a layer of a sung stack is
    # part of that sound, not an ad-lib – it must never fall under the ad-lib / backing rule.
    for i in free:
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
            if out[j]["role"] in ("lead", "lead2", "double", "chorus") and ratio >= 0.5 and _corr_ij(envs, stats, i, j) >= 0.7:
                out[i].update(role="double", why="bal_why_double_of")
                break
            if out[j]["role"] in SUPPORT + ("double",) and 0.5 <= ratio <= 2.0 and min(ci, cj) >= 0.08 * lc \
                    and min(stats[i]["phrase"], stats[j]["phrase"]) >= 1.5 and _corr_ij(envs, stats, i, j) >= 0.8:
                out[i].update(role="double", why="bal_why_layer")
                break
    lconf = info["lead_confidence"]
    if lconf != CERTAIN:                 # the reference itself is not sure -> nothing is safe to lower against it
        for i in free:
            if i != lead and out[i]["role"] in SUPPORT and out[i]["confidence"] == CERTAIN:
                out[i]["confidence"] = PROBABLE if lconf == PROBABLE else UNCERTAIN
    info["leads"] = sorted(set(info["leads"]))
    return finish()


def out_role_sung(role, s):
    """A chorus-named track that is sung (long phrases) is surely chorus material; short shouts only probably."""
    return s["phrase"] >= 1.5


def classify(names, envs, stats, manual=None, ids=None):
    """-> [dict(role, confidence, certain, why, source)]. manual: {track id (default: name): role} = final."""
    return classify_ex(names, envs, stats, manual, ids)[0]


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
    """Pool job. tracks: [dict(name, dry, wet, fx_gain, volume_db, locked, id?)]. -> JSON-safe dict:
    roles, lead level, per track (id, role, role_name, confidence, source, level before, proposed cut dB, level
    after, reason), group before/after, verified (re-measured hierarchy), nothing (balance already fine),
    lead_confidence / ask / needs_confirm / ambiguous (track ids) for the role questions of 1.1.0.
    manual_roles: {track id: role}; a track's id is its "id" key, its name when it has none."""
    names = [t["name"] for t in tracks]
    ids = [t.get("id") or t["name"] for t in tracks]
    envs, stats = measure(tracks)
    roles, info = classify_ex(names, envs, stats, manual_roles, ids)
    leads = [i for i, r in enumerate(roles) if r["role"] in ("lead", "lead2")]
    out = dict(tracks=[], lead_level=None, group_before=None, group_after=None, verified=False, nothing=True,
               reason="bal_r_none", lead_confidence=info["lead_confidence"], lead_source=info["lead_source"],
               ask=info["ask"], needs_confirm=[ids[i] for i in info["needs_confirm"]],
               ambiguous=[ids[i] for i in info["ambiguous"]], leads=[ids[i] for i in leads])

    def base(i, r):
        return dict(id=ids[i], name=names[i], role=r["role"], role_name=PUBLIC.get(r["role"], "UNCERTAIN"),
                    certain=r["certain"], confidence=r["confidence"], source=r["source"], why=r["why"])
    if not leads:
        for i, r in enumerate(roles):
            out["tracks"].append(dict(base(i, r), level=round(stats[i]["level"], 1), cut=0.0,
                                      after=round(stats[i]["level"], 1), reason="bal_skip_no_lead"))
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
        # the user's explicit values are final: a double's own proportion AND a track SMART was unsure about
        # (ASSISTED "lower? (role uncertain)") – approved = executed; leads are never lowered
        movable = movable + [i for i, r in enumerate(roles) if i not in movable and r["role"] not in ("lead", "lead2")
                             and not tracks[i].get("locked") and fixed.get(names[i])]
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
    need = {i: round(cut.get(i, 0.0), 1) for i in movable_calc}   # what the target needs (before the limits)
    for i in movable_calc:                                  # limits: ≤ 12 dB IN TOTAL, stay audible, 0.5 dB steps
        room = max(0.0, MAX_CUT - float(tracks[i].get("auto_cut", 0.0) or 0.0))   # 1.2.0: SMART cuts so far count
        c = min(cut.get(i, 0.0), room, max(0.0, stats[i]["level"] - (L - FLOOR)))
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
        elif r["role"] == "chorus":
            reason = "bal_keep_chorus"
        elif fixed is not None and c > 0:
            reason = "bal_cut"                          # the user approved this value
        elif not r["certain"]:
            reason = "bal_skip_uncertain"
        elif tracks[i].get("locked"):
            reason = "bal_skip_locked"
        elif fixed is not None and fixed.get(names[i], 0.0) is None:
            reason = "bal_rejected"
        elif c > 0:
            reason = "bal_cut"
        elif i in need and need[i] >= MIN_CHANGE:
            reason = "bal_cap_reached"                  # the target needs more, but the 12 dB total is used up
        else:
            reason = "bal_ok_already"
        out["tracks"].append(dict(base(i, r), level=round(stats[i]["level"], 1), rel=round(stats[i]["level"] - L, 1), cut=c,
                                  after=round(stats[i]["level"] - c, 1), rel_after=round(stats[i]["level"] - c - L, 1),
                                  reason=reason, coverage=round(stats[i]["coverage"], 3),
                                  **_cap_info(i, c, need, tracks)))
    out["nothing"] = not any(t["cut"] > 0 for t in out["tracks"])
    out.update(verify(out))
    if out["nothing"] and info["lead_confidence"] != CERTAIN:
        out["reason"] = "bal_r_lead_unsure"           # nothing lowered BECAUSE the lead is not sure – not "all fine"
    return out


def _cap_info(i, c, need, tracks):
    """1.2.0: the 12 dB safety limit is a TOTAL of automatic lowering (all SMART runs); manual volume is separate."""
    if i not in need:
        return {}
    prev = float(tracks[i].get("auto_cut", 0.0) or 0.0)
    capped = need[i] - c > 0.25 and prev + c >= MAX_CUT - 0.01
    return dict(need=need[i], auto_before=round(prev, 1), auto_total=round(prev + c, 1), capped=capped)


def verify(p):
    """Re-check the proposal (or the user's edited values) on the measured levels: every certain supporting
    track ≥ 6 dB under the lead (or locked / at the floor), the group ≥ 3 dB under it where it overlaps."""
    bad = []
    for t in p["tracks"]:
        if t["role"] in SUPPORT and t["certain"] and t["reason"] not in ("bal_skip_locked", "bal_rejected"):
            if t.get("rel_after", 0) > -TARGET_EACH + 0.5 and not t.get("capped") and t["rel_after"] > -FLOOR + 0.5:
                bad.append(t["name"])
    g = p.get("group_after")
    group_ok = g is None or g <= -TARGET_GROUP + 0.5
    capped = [t["name"] for t in p["tracks"] if t.get("capped")]
    ok = not bad and group_ok and not capped
    reason = "bal_r_ok" if ok else ("bal_r_capped" if capped and not bad else
                                    "bal_r_partial" if not p["nothing"] else "bal_r_still")
    return dict(verified=ok, reason=reason, still=bad, group_ok=group_ok, capped=capped)


