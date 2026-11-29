"""Smart Album Mastering: the album is analyzed as a whole, a common reference is found (robust median of the
songs, or the Reference Track), and every song gets its OWN mastering chain (master.MasterPreset) – corrective EQ
only in zones where it clearly sticks out from the album, compression adjusted only when its dynamics are far from
the rest. Songs that already fit get the plain base chain. Loudness is NOT handled here – the existing
normalization (Equal choruses / average / album gain, profiles, true-peak ceiling) does that afterwards.
Deterministic; analysis is a process-pool job."""
import os
from dataclasses import replace

import numpy as np

from . import analysis as A
from . import dsp
from . import master as M
from .. import log as L

# tonal zones (Hz) – the corrective filter for each: (type, f0, q, max |gain| dB)
ZONES = [("sub", 30, 60, ("low", 45, 0.7, 2.5)),
         ("bass", 60, 160, ("peak", 100, 0.8, 2.5)),
         ("lowmid", 160, 500, ("peak", 300, 0.9, 2.0)),
         ("mid", 500, 2000, ("peak", 1000, 0.8, 1.5)),
         ("presence", 2000, 6000, ("peak", 3500, 0.9, 2.0)),
         ("air", 6000, 16000, ("high", 10000, 0.7, 2.0))]
ZONE_KEYS = [z[0] for z in ZONES]
MIN_DEV = 1.5            # dB – smaller differences are the song's own character
MAD_K = 2.0              # … and it must stick out more than MAD_K × the album's typical spread
PERSIST = 0.6            # share of the song's sections that must deviate the same way
STRENGTH = 0.5           # correct half of the difference (keeps the song's character)
BASE = "gentle"          # base chain for every song (light glue); a Reference Track may suggest another


def _zones(spec):
    s = A.tilt(spec)
    out = {}
    for k, lo, hi, _f in ZONES:
        sel = (A.BANDS >= lo) & (A.BANDS < hi) & (s > -100)
        out[k] = float(10 * np.log10((10 ** (s[sel] / 10)).mean())) if sel.any() else -60.0
    return out


def analyze_track(path):
    """Pool job: tonal zones (whole song + 8 s sections), PLR, LRA, loudness."""
    x, fs = A._load_any(path)
    return analyze_signal(x, fs, path)


def analyze_signal(x, fs, path, keep_spectrum=False):
    """analyze_track on already loaded audio (refmatch.profile reuses it without a second decode)."""
    fr = np.asarray(A.band_frames(x, fs, hop_s=0.1, win_s=0.2), dtype=np.float32)
    spec = A.average_spectrum(fr)
    tot = 10 * np.log10((10 ** (fr / 10)).sum(axis=1) + 1e-12)
    loud = tot > tot.max() - 20
    segs, seg_info = [], []
    for s in range(0, len(fr) - 40, 80):
        sel = loud[s:s + 80]
        if sel.sum() >= 25:
            segs.append(_zones(A.average_spectrum(fr[s:s + 80][sel])))
            seg_info.append((round(s * 0.1, 1), round(float(np.median(tot[s:s + 80][sel])), 2)))
    lufs = dsp.integrated_lufs(x, fs)
    st = dsp.short_term(x, fs, 0.5)
    st = st[st > -60]
    tp = dsp.true_peak_db(x)
    r = dict(path=path, zones=_zones(spec), segments=segs, lufs=lufs, tp=tp, lra=dsp.loudness_range(x, fs),
             plr=tp - (float(np.percentile(st, 95)) if st.size else lufs), seconds=len(x) / fs)
    if keep_spectrum:
        r["spectrum"] = [float(v) for v in spec]
        r["seg_info"] = seg_info                        # (start s, median level dB) per 8 s section
        act = np.nonzero(tot > tot.max() - 50)[0]       # active span: leading / trailing silence left out
        r["active"] = (round(float(act[0]) * 0.1, 1), round(float(act[-1] + 1) * 0.1, 1)) if act.size else (0.0, 0.0)
    L.log(f"{os.path.basename(path)}: smart album – " + ", ".join(f"{k} {v:+.1f}" for k, v in r["zones"].items())
          + f", PLR {r['plr']:.1f}, LRA {r['lra']:.1f}", tag="album")
    return r


def _zones_mean(segs):
    """Mean zone levels of several 8 s sections (None when there are none)."""
    return {k: float(np.mean([g[k] for g in segs])) for k in ZONE_KEYS} if segs else None


def _wmedian(v, w):
    """Median of the songs (an even count -> the middle of the two central songs, so two songs meet halfway)."""
    return float(np.median(np.asarray(v, dtype=np.float64))) if len(v) else 0.0


def album_target(analyses, reference=None):
    """Common reference: per zone the duration-weighted median of the songs, outliers left out.
    With a Reference Track its tone is the target (the user's explicit choice)."""
    w = [max(a["seconds"], 1.0) for a in analyses]
    tgt, spread = {}, {}
    for k in ZONE_KEYS:
        v = np.array([a["zones"][k] for a in analyses])
        med = _wmedian(v, w)
        mad = float(np.median(np.abs(v - med))) if len(v) > 2 else 0.0
        keep = np.abs(v - med) <= max(MIN_DEV, 2.5 * mad) if len(v) > 2 else np.ones(len(v), bool)
        tgt[k] = _wmedian(v[keep], np.asarray(w)[keep]) if keep.any() else med
        spread[k] = max(mad, 0.75)
    if reference and reference.get("spectrum"):
        tgt = _zones(np.asarray(reference["spectrum"]))
    plr = [a["plr"] for a in analyses]
    lra = [a["lra"] for a in analyses]
    return dict(zones=tgt, spread=spread, plr=_wmedian(plr, w), lra=_wmedian(lra, w),
                reference=bool(reference and reference.get("spectrum")))


def _persist(a, k, dev):
    """Share of 8 s sections where the zone deviates the same way (vs the song's own level of the other zones)."""
    segs = a.get("segments") or []
    if not segs:
        return 1.0
    base = a["zones"][k] - dev
    hit = 0
    for s in segs:
        shift = float(np.median([s[z] - a["zones"][z] for z in ZONE_KEYS]))
        hit += (s[k] - shift - base) * np.sign(dev) > MIN_DEV / 2
    return hit / len(segs)


def plan_track(a, target, base_key=BASE, n_tracks=2, tone_done=False):
    """Per-song chain + human-readable notes. notes: list of (kind, zone/None, value).
    tone_done: the tone was already matched (Smart Reference Matching) -> no second tonal correction here."""
    base = M.PRESETS[base_key]
    eq, notes = list(base.eq), []
    if tone_done:
        notes.append(("ref_tone", None, 0.0, None))
    devs = {k: a["zones"][k] - target["zones"][k] for k in ZONE_KEYS}
    off = float(np.median(list(devs.values())))          # common offset = normalization artefact, not tone
    devs = {k: d - off for k, d in devs.items()}
    main = max(abs(d) for d in devs.values())
    for k, _lo, _hi, (typ, f0, q, gmax) in ZONES if not tone_done else ():
        dev = devs[k]
        if abs(dev) < 0.5 * main:          # side effect of the main difference (zones are relative), not its own
            continue
        need = max(MIN_DEV, MAD_K * target["spread"][k]) if not target["reference"] else MIN_DEV + 0.5
        if n_tracks < 2 and not target["reference"]:
            continue
        if abs(dev) < need or _persist(a, k, dev) < PERSIST:
            continue
        g = float(np.clip(-STRENGTH * dev, -gmax, gmax))
        if abs(g) < 0.5:
            continue
        eq.append((typ, f0, round(g, 1), q))
        notes.append(("eq", k, round(g, 1), round(dev, 1)))
    thr, ratio, sat = base.comp_thr, base.comp_ratio, base.saturation
    if n_tracks >= 2 or target["reference"]:
        d = a["plr"] - target["plr"]
        if d > 4.0 and a["lra"] > target["lra"] + 3.0:      # far more dynamic than the album: a little more glue
            ratio, thr = min(3.0, base.comp_ratio + 0.5), base.comp_thr - 1.5
            notes.append(("dyn_more", None, round(d, 1), None))
        elif d < -3.0:                                        # already squashed: less compression, no grit
            ratio, sat = max(1.0, base.comp_ratio - 0.5), base.saturation * 0.5
            notes.append(("dyn_less", None, round(d, 1), None))
    p = replace(base, key=f"smart:{os.path.basename(a['path'])}", eq=eq, comp_thr=thr, comp_ratio=ratio,
                saturation=sat)
    return p, notes


def plan_album(analyses, reference=None, base_key=None, tone_done=()):
    """{path: (MasterPreset, notes)} + target. base_key: None -> BASE (or the Reference Track suggestion).
    tone_done: paths whose tone Smart Reference Matching already corrected (no double correction)."""
    target = album_target(analyses, reference)
    base_key = base_key or BASE
    out = {a["path"]: plan_track(a, target, base_key, len(analyses), a["path"] in tone_done) for a in analyses}
    return out, target


def spread(analyses_or_zones):
    """Album tonal spread: mean over zones of the (robust) spread of the songs – smaller = more consistent."""
    zs = [a["zones"] if "zones" in a else a for a in analyses_or_zones]
    if len(zs) < 2:
        return 0.0
    vals = []
    for k in ZONE_KEYS:
        v = np.array([z[k] for z in zs])
        vals.append(float(np.percentile(v, 90) - np.percentile(v, 10)) / 2)
    return float(np.mean(vals))


def predicted_zones(a, notes):
    """Zones after the planned corrections (approximation: each correction moves its zone by its gain)."""
    z = dict(a["zones"])
    for kind, k, g, _d in notes:
        if kind == "eq":
            z[k] += g
    return z


def zones_of(x, fs):
    """Tonal zones of a rendered song (quality check after export)."""
    return _zones(A.average_spectrum(A.band_frames(x, fs, 0.25, 0.4)))


def verdict(sp):
    return "very" if sp < 1.5 else "ok" if sp < 2.5 else "varied"


def report(results, analyses, plan, target, tr):
    """Plain-language album report (appended to the normalization report)."""
    by = {a["path"]: a for a in analyses}
    lines = ["", tr("sa_head"), "=" * 72]
    before = spread([by[r["info"].path] for r in results if r["info"].path in by])
    after_z = [r["stats"].get("zones") for r in results if r["stats"].get("zones")]
    after = spread(after_z) if len(after_z) == len(results) else before
    lines.append(tr("sa_tone", before=before, after=after, word=tr("sa_v_" + verdict(after))))
    loud = [r["stats"]["loud"] for r in results]
    lines.append(tr("sa_loud", lo=min(loud), hi=max(loud), d=max(loud) - min(loud),
                    word=tr("sa_lv_ok") if max(loud) - min(loud) <= 1.5 else tr("sa_lv_diff")))
    lra = [(r["stats"]["lra"], n) for n, r in enumerate(results, 1)]
    lines.append(tr("sa_dyn", lo=min(lra)[0], lo_n=min(lra)[1], hi=max(lra)[0], hi_n=max(lra)[1]))
    if target["reference"]:
        lines.append(tr("sa_ref"))
    # songs with the most corrections
    weight = []
    for n, r in enumerate(results, 1):
        notes = plan.get(r["info"].path, (None, []))[1]
        weight.append((sum(abs(g) for kind, _k, g, _d in notes if kind == "eq") + 1.0 * sum(
            1 for kind, *_ in notes if kind not in ("eq", "ref_tone")), n))
    top = [n for w, n in sorted(weight, reverse=True) if w > 0][:3]
    lines.append(tr("sa_top", tracks=", ".join(f"{n:02d}" for n in top)) if top else tr("sa_top_none"))
    lines += ["", tr("sa_per_track")]
    for n, r in enumerate(results, 1):
        name = os.path.basename(r["info"].path)[:34]
        notes = plan.get(r["info"].path, (None, []))[1]
        st = r["stats"]
        lines.append(f"{n:02d}  {name:34s}  {st['lufs']:6.1f} LUFS  {st['true_peak']:5.1f} dBTP  LRA {st['lra']:4.1f}")
        if not notes:
            lines.append("      ✓ " + tr("sa_fits"))
        for kind, k, g, d in notes:
            if kind == "eq":
                lines.append("      • " + tr("sa_eq", zone=tr("sa_z_" + k), g=g,
                                              why=tr("sa_more" if d > 0 else "sa_less", d=abs(d))))
            else:
                lines.append("      • " + tr("sa_" + kind))
        z = st.get("zones")
        if z:
            left = [k for k in ZONE_KEYS
                    if abs(z[k] - target["zones"][k] - (np.mean([zz[k] for zz in after_z]) - target["zones"][k]))
                    > max(2.5, 2.5 * target["spread"][k])]
            if left:
                lines.append("      ! " + tr("sa_still", zones=", ".join(tr("sa_z_" + k) for k in left)))
    lines += ["", tr("sa_explain")]
    return "\n".join(lines)
