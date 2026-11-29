"""Diagnosis: existing analyzers' results -> Findings (severity, confidence, status, zone, evidence).

Sources (no new measurement code):
  doctor.analyze / doctor.diagnose  – tone (bass, mud, harsh, air) with persistence, clipping, DC, polarity,
                                      bass phase, mono loss, balance, rumble, dynamics (PLR, LRA), loudness
  cleanup.repair_audio report       – clicks, crackle, long clipping, dropouts
  refmatch core profile             – transients, width, density (reported, not corrected)
"""
from .. import doctor as D
from .types import Finding

# doctor key -> (tone zone, base severity of a "fix" finding)
ZONE_OF = {"bass": "bass", "thin": "bass", "mud": "lowmid", "harsh": "presence", "bright": "air", "dull": "air",
           "sub": "sub"}
DEFECTS = {"dc", "polarity", "clip", "bass_phase", "balance", "sub"}
UNSAFE = {"squashed", "mono", "silent", "vquiet"}          # cannot be fixed safely – only reported
NORMALISED = {"tp", "quiet", "vhot"}                       # handled by normalization / limiter, no action


def _num(v):
    try:
        return float(str(v).replace("−", "-").split()[0].replace("PLR", "").replace("LRA", "") or 0)
    except (ValueError, IndexError):
        return None


def _persist_conf(m, key):
    lo, hi = (D.VOC if m.get("_ctx") == "vocal" else D.MIX).get(key, (None, None))
    if lo is None or not m.get("segments"):
        return 0.8
    return float(D._persist(m, key, lo, hi))


def from_doctor(m, findings, base_conf=1.0):
    out = []
    for f in findings:
        k, sev = f["key"], f["sev"]
        if k == "all_ok":
            continue
        zone = ZONE_OF.get(k, "")
        dkey = {"bright": "air", "dull": "air", "thin": "bass"}.get(k, k)
        conf = base_conf * (_persist_conf(m, dkey) if dkey in ("bass", "mud", "harsh", "air") else 1.0)
        if sev == "fix":
            severity = 0.8 if k in DEFECTS else 0.6
            status = "needs_action"
        elif sev == "warn":
            severity, status = 0.9, ("unsafe" if k in UNSAFE else "needs_action")
        elif sev == "info":
            severity, status = 0.2, "detected"
        else:
            continue
        if k in NORMALISED:
            severity, status = min(severity, 0.3), "detected"
        out.append(Finding(key=k, source="doctor", severity=severity, confidence=max(0.05, min(1.0, conf)),
                           status=status, zone=zone, value=_num(f["value"]), reason=f["why"],
                           evidence=dict(normal=f["normal"], action=f["action"], fix=f["fix"])))
    return out


def from_repair(report):
    """cleanup.repair_audio report -> Findings. Fixed clicks = needs_action (repair), crackle/long clips = unsafe."""
    out, by = [], {}
    for r in report:
        by.setdefault((r["kind"], bool(r["fixed"])), []).append(r)
    for (kind, fixed), rs in sorted(by.items()):
        n = sum(r.get("n", 1) for r in rs)
        if fixed:
            out.append(Finding(key=f"repair_{kind}", source="repair", severity=min(1.0, 0.3 + 0.05 * n),
                               confidence=0.9, status="needs_action", value=n, reason=f"rp_{kind}",
                               evidence=dict(times=[round(r["t"], 2) for r in rs[:40]])))
        else:
            out.append(Finding(key=f"repair_{kind}", source="repair", severity=min(1.0, 0.5 + 0.05 * n),
                               confidence=0.8, status="unsafe", value=n, reason=f"rp_{kind}_risky",
                               evidence=dict(times=[round(r["t"], 2) for r in rs[:40]])))
    return out


def from_core(core):
    """Character measurements – reported as detected (never an automatic correction)."""
    out = []
    tr = core.get("transient")
    if tr is not None:
        soft = tr < 6.0
        out.append(Finding(key="transients_soft" if soft else "transients", source="profile",
                           severity=0.3 if soft else 0.0, confidence=core.get("confidence", 0.5), value=tr,
                           reason="in_transients"))
    w = (core.get("width") or {}).get("mid")
    if w is not None and not core.get("mono"):
        out.append(Finding(key="width", source="profile", severity=0.0, confidence=core.get("confidence", 0.5),
                           value=w, reason="in_width"))
    out.append(Finding(key="loudness", source="profile", severity=0.0, confidence=1.0,
                       value=core.get("lufs", -70.0), reason="in_loudness"))
    return out
