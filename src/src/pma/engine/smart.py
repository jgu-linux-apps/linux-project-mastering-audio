"""Smart Vocal Processing: analysis of a single vocal recording and gentle, bounded adaptation of the
chosen preset's DSP parameters (high-pass, corrective EQ, de-esser, compressor, saturation) + repair of
clipped peaks / inverted channel. The preset keeps its character: its own EQ bands stay untouched,
the corrections are relative to a neutral vocal and always clamped. Deterministic (no randomness).
Not used for the Manual and Sample options."""
import math
import os
from dataclasses import replace

import numpy as np
from scipy import signal
from scipy.interpolate import CubicSpline

from . import analysis as A
from . import dsp
from .. import log as L

VERSION = 3             # goes into the render cache key – bump when the rules change
SKIP = ("manual", "sample", "raw")

# neutral vocal (dB relative to the reference region of each check) and max correction (dB)
# (long-term average spectrum of a sung / spoken voice, close-miked)
LOW_REF = -8.0          # 60–160 Hz vs 200 Hz–5 kHz
MUD_REF = 6.0           # 200–500 Hz vs 1–3 kHz
HARSH_REF = -8.0        # 2.5–5 kHz vs 500 Hz–1.6 kHz
AIR_REF = -16.0         # 8–12.5 kHz vs 1–4 kHz
EQ_MAX = 3.0
EQ_DEADBAND = 3.0       # deviations smaller than this are left alone (no change for good recordings)
SIB_REF = 20.0          # sibilance peak (p98 − median of the >5 kHz/total ratio, dB)
CREST_REF = 12.0        # 10 ms peak vs integrated loudness of a natural vocal (dB)
BREATH_DB = -9.0        # breaths between phrases: turned down before the compressor …
BREATH_POST_DB = -8.0   # … and again after it (the compressor lifts quiet parts back up) – about −15 dB in total
TP_SAFE = -1.0          # smart output never peaks above this (dBTP)


def _band_db(spec, lo, hi):
    sel = (A.BANDS >= lo) & (A.BANDS <= hi) & (spec > -100)
    return float(10 * np.log10((10 ** (spec[sel] / 10)).mean() + 1e-12)) if sel.any() else -120.0


def _clip_runs(m, thr):
    """(start, end) of runs of >= 3 consecutive samples at or above thr (|x|)."""
    hot = np.abs(m) >= thr
    if not hot.any():
        return []
    d = np.diff(np.concatenate([[0], hot.astype(np.int8), [0]]))
    st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    keep = (en - st) >= 3
    return list(zip(st[keep].tolist(), en[keep].tolist()))


def analyze_vocal(x, fs):
    """Measures the raw recording. Returns a dict of plain floats (logged and used by adapt())."""
    x = np.asarray(x, dtype=np.float32)
    a = {}
    # stereo: inverted channel (vocals are mono at heart) – measured first, the rest on the fixed signal
    if x.shape[1] == 2 and np.std(x[:, 0]) > 1e-6 and np.std(x[:, 1]) > 1e-6:
        a["corr"] = float(np.corrcoef(x[::4, 0], x[::4, 1])[0, 1])
    else:
        a["corr"] = 1.0
    if a["corr"] < -0.3:
        x = x * np.array([1.0, -1.0], dtype=np.float32)
    m = x.mean(axis=1)
    peak = float(np.abs(x).max()) if len(x) else 0.0
    a["peak_db"] = dsp.db(max(peak, 1e-9))
    a["lufs"] = dsp.integrated_lufs(x, fs)
    a["silent"] = a["lufs"] < -60 or len(x) < fs // 2
    if a["silent"]:
        return a
    # clipping: flat tops at the recording's own maximum
    thr = peak * 0.995
    a["clip_runs"] = sum(len(_clip_runs(x[:, c], thr)) for c in range(x.shape[1])) if peak > 0.5 else 0
    a["dc"] = float(np.abs(x.mean(axis=0)).max())
    # tonal balance on active (sung) frames
    spec = A.average_spectrum(A.band_frames(x, fs, hop_s=0.1, win_s=0.2))
    a["low"] = _band_db(spec, 60, 160) - _band_db(spec, 200, 5000)
    a["mud"] = _band_db(spec, 200, 500) - _band_db(spec, 1000, 3150)
    a["harsh"] = _band_db(spec, 2500, 5000) - _band_db(spec, 500, 1600)
    a["air"] = _band_db(spec, 8000, 12500) - _band_db(spec, 1000, 4000) if fs >= 32000 else AIR_REF
    # dynamics: loudness range + crest (peak of 10 ms blocks vs loudness)
    a["lra"] = dsp.loudness_range(x, fs)
    blk = max(16, int(fs * 0.01))
    nb = len(m) // blk
    e = 10 * np.log10((m[:nb * blk].reshape(nb, blk) ** 2).mean(axis=1) + 1e-12)
    act = e > e.max() - 40
    a["crest"] = float(np.percentile(e[act], 99.5) + 3.01 - a["lufs"]) if act.any() else CREST_REF
    a["noise"] = float(np.percentile(e, 10) - np.percentile(e[act], 50)) if act.any() else -60.0
    # sibilance (same measure as the de-esser): >5 kHz energy relative to the whole, 3 ms blocks
    hb = signal.sosfilt(signal.butter(2, 5000, "highpass", fs=fs, output="sos"), m)
    b3 = max(16, int(fs * 0.003))
    n3 = len(m) // b3
    e_hb = 10 * np.log10((hb[:n3 * b3].reshape(n3, b3) ** 2).mean(axis=1) + 1e-12)
    e_all = 10 * np.log10((m[:n3 * b3].reshape(n3, b3) ** 2).mean(axis=1) + 1e-12)
    rel = (e_hb - e_all)[e_all > e_all.max() - 40]
    a["sib"] = float(np.percentile(rel, 98) - np.median(rel)) if rel.size else 0.0
    # where the "s" sits: strongest 1/3-octave band 4–10 kHz on the hissiest frames
    if rel.size and fs >= 24000:
        fr = np.asarray(A.band_frames(x, fs, hop_s=0.02, win_s=0.02), dtype=np.float32)
        hi_sel = (A.BANDS >= 4000) & (A.BANDS <= 10000)
        hiss = 10 * np.log10((10 ** (fr[:, A.BANDS >= 5000] / 10)).sum(axis=1) + 1e-12) - \
            10 * np.log10((10 ** (fr / 10)).sum(axis=1) + 1e-12)
        top = fr[hiss >= np.percentile(hiss, 97)] - 10 * np.log10(A.BANDS)[None, :]   # per-Hz density
        a["sib_hz"] = float(A.BANDS[hi_sel][int(np.argmax(top[:, hi_sel].mean(axis=0)))]) if len(top) else 6300.0
    else:
        a["sib_hz"] = 6300.0
    # lowest sung pitch (protects deep voices from the high-pass); loudest 30 s is enough
    seg = m[: int(fs * 30)]
    f0, _hop = _pitch(seg, fs)
    v = f0[f0 > 0]
    a["f0_low"] = float(np.percentile(v, 5)) if v.size > 20 else 0.0
    return a


def _pitch(m, fs):
    from .vocal import detect_pitch
    return detect_pitch(m, fs, hop_s=0.02)


def flat_runs(col, thr, tol=1.0 / 32768, min_len=4):
    """Clip runs that are really flat (samples equal within 1 step of 16-bit audio). A smooth wave top also has
    >= 3 samples above 99.5 % of the peak – that is not clipping and must not be reported or 'repaired'."""
    out = []
    for s, e in _clip_runs(col, thr):
        seg = np.abs(col[s:e])
        if e - s >= min_len and seg.max() - seg.min() <= tol:
            out.append((s, e))
    return out


def redraw_clips(x, fs, thr, max_s=0.004, flat_only=False, min_len=4):
    """In place: re-draws clipped tops (runs >= 3 samples at |x| >= thr) up to max_s long with a cubic curve
    through the neighbours. Returns (redrawn, [(channel, start, end) of longer runs – left alone])."""
    done, long_runs = 0, []
    for c in range(x.shape[1]):
        col = x[:, c]
        for s, e in (flat_runs(col, thr, min_len=min_len) if flat_only else _clip_runs(col, thr))[:50000]:
            if e - s > int(fs * max_s):                  # longer than 4 ms – not a peak, leave it
                long_runs.append((c, s, e))
                continue
            k = 4
            lo, hi = max(0, s - k), min(len(col), e + k)
            xs = np.r_[np.arange(lo, s), np.arange(e, hi)]
            if len(xs) < 4:
                continue
            y = CubicSpline(xs, col[xs])(np.arange(s, e))
            sgn = np.sign(col[s])
            # only extend the top outwards, never pull it in, max +6 dB
            col[s:e] = sgn * np.clip(np.abs(y), np.abs(col[s:e]), np.abs(col[s:e]) * 2.0)
            done += 1
    return done, long_runs


def repair(x, fs, a, name=""):
    """Fixes problems the chain cannot hide: clipped tops (cubic re-draw) and an inverted channel."""
    if a.get("silent"):
        return x
    x = np.array(x, dtype=np.float32, copy=True)
    if a.get("corr", 1.0) < -0.3:
        x[:, 1] = -x[:, 1]
        L.log(f"{name}: smart – inverted channel fixed (corr {a['corr']:.2f})", tag="smart")
    if a.get("clip_runs", 0) >= 1:
        done, _long = redraw_clips(x, fs, float(np.abs(x).max()) * 0.995)
        L.log(f"{name}: smart – {done} clipped peaks redrawn", tag="smart")
    return x


def _corr(dev, ref):
    """Half of the deviation beyond the dead band, opposite sign, clamped to ±EQ_MAX."""
    d = dev - ref
    if abs(d) < EQ_DEADBAND:
        return 0.0
    d -= math.copysign(EQ_DEADBAND, d)
    return float(np.clip(-0.5 * d, -EQ_MAX, EQ_MAX))


def adapt(p, a):
    """Returns (new preset, notes). The preset's own EQ stays; corrective bands are appended."""
    if a.get("silent") or p.key in SKIP:
        return p, []
    notes = []
    hp = p.hp
    if a["low"] > LOW_REF + EQ_DEADBAND:
        want = p.hp + min(40.0, 8.0 * (a["low"] - LOW_REF - EQ_DEADBAND))
        if a["f0_low"] > 0:
            want = min(want, 0.75 * a["f0_low"])
        if want > hp + 2:
            hp = round(want)
            notes.append(f"low-cut {p.hp:g}→{hp:g} Hz")
    eq = list(p.eq)
    for key, ref, band, label in (("mud", MUD_REF, ("peak", 300, 1.0), "mud"),
                                  ("harsh", HARSH_REF, ("peak", 3500, 1.2), "presence"),
                                  ("air", AIR_REF, ("high", 10000, 0.7), "air")):
        g = _corr(a[key], ref)
        if key == "air":
            g = max(g, -2.0)                                     # never dull a bright voice much
        if key == "mud":
            g = min(g, 0.0) if a[key] > ref else min(g, 1.5)     # a thin voice gets only a little body back
        if g:
            eq.append((band[0], band[1], round(g, 1), band[2]))
            notes.append(f"{label} {g:+.1f} dB")
    # de-esser: threshold by how much the recording hisses, band where the "s" actually is
    deess = p.deess
    if p.deess < 30:
        d = float(np.clip(-(a["sib"] - SIB_REF) * 0.25, -3.0, 3.0))
        if abs(d) >= 1.0:
            deess = round(p.deess + d, 1)
            notes.append(f"de-esser {d:+.1f} dB")
    f0 = float(np.clip(a["sib_hz"] * 0.75, 4500, 6500))      # moderate moves around the default 5.5 kHz
    # compressor: an already squashed take gets less, a very dynamic one a bit more
    thr, ratio = p.comp_thr, p.comp_ratio
    if ratio > 1:
        c = a["crest"] - CREST_REF
        if c < -3:
            ratio = max(1.5, ratio - min(1.0, -(c + 3) * 0.2))
            thr = p.comp_thr + min(3.0, -(c + 3) * 0.5)
        elif a["lra"] > 10:
            ratio = ratio + min(1.0, (a["lra"] - 10) * 0.15)
            thr = p.comp_thr - min(3.0, (a["lra"] - 10) * 0.4)
        ratio, thr = round(ratio, 2), round(thr, 1)
        if (ratio, thr) != (p.comp_ratio, p.comp_thr):
            notes.append(f"comp {p.comp_ratio:g}:1 {p.comp_thr:g} dB → {ratio:g}:1 {thr:g} dB")
    # saturation: less on clipped or noisy takes (it would only add grit and lift the hiss)
    sat = p.saturation
    if a.get("clip_runs", 0) >= 1 or a["noise"] > -35:
        sat = round(p.saturation * 0.5, 3)
        if sat != p.saturation:
            notes.append(f"saturation {p.saturation:g}→{sat:g}")
    return replace(p, hp=hp, eq=eq, deess=deess, deess_f0=f0, comp_thr=thr, comp_ratio=ratio,
                   saturation=sat), notes


def summary(a):
    if a.get("silent"):
        return "silent / too short"
    return (f"{a['lufs']:.1f} LUFS, peak {a['peak_db']:.1f} dBFS, crest {a['crest']:.1f}, LRA {a['lra']:.1f}, "
            f"low {a['low']:+.1f}, mud {a['mud']:+.1f}, harsh {a['harsh']:+.1f}, air {a['air']:+.1f}, "
            f"sib {a['sib']:.1f} @ {a['sib_hz']:g} Hz, f0 low {a['f0_low']:.0f} Hz, clips {a['clip_runs']}, "
            f"noise {a['noise']:.0f}")


def safety(x, fs, name=""):
    """Last step of a smart render: a transparent peak guard, so the dry track never clips."""
    tp = dsp.true_peak_db(x)
    if tp > TP_SAFE:
        x = np.asarray(dsp.limiter(x, fs, TP_SAFE)[0], dtype=np.float32)
        L.log(f"{name}: smart – peak guard {tp:+.1f} → {TP_SAFE:g} dBTP", tag="smart")
    return x


def breaths(x, fs, name=""):
    """Turns down audible breaths: unvoiced, breathy (energy 0.5–5 kHz, not an "s"), clearly quieter than the
    singing, 150 ms – 1 s long. Compression later lifts them, so they are lowered before it.
    Returns (signal, number of breaths)."""
    x = np.asarray(x, dtype=np.float32)
    m = x.mean(axis=1).astype(np.float64)
    hop = int(fs * 0.01)
    nb = len(m) // hop
    if nb < 50:
        return x, 0, None
    fr = lambda s: 10 * np.log10((s[:nb * hop].reshape(nb, hop) ** 2).mean(axis=1) + 1e-12)  # noqa: E731
    e = fr(m)
    e_bp = fr(signal.sosfilt(signal.butter(2, [500, 5000], "bandpass", fs=fs, output="sos"), m))
    e_hp = fr(signal.sosfilt(signal.butter(2, 5000, "highpass", fs=fs, output="sos"), m))
    e_lp = fr(signal.sosfilt(signal.butter(2, 300, "lowpass", fs=fs, output="sos"), m))
    f0, phop = _pitch_hop(m, fs)
    voiced = np.zeros(nb, bool)
    vi = np.flatnonzero(f0 > 0) * phop // hop
    for d in (-2, -1, 0, 1, 2):                       # a little margin around sung frames
        voiced[np.clip(vi + d, 0, nb - 1)] = True
    if voiced.sum() < 20:
        return x, 0, None
    sung = float(np.percentile(e[voiced], 75))       # level of the actual singing
    floor = float(np.percentile(e, 5))
    cand = (~voiced) & (e < sung - 4) & (e > floor + 8) & (e_bp > e_hp) & (e_bp > e_lp + 3)
    # runs (1-frame holes closed)
    c = cand.copy()
    c[1:-1] |= cand[:-2] & cand[2:]
    d = np.diff(np.concatenate([[0], c.astype(np.int8), [0]]))
    st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    runs = []
    for s, t in zip(st.tolist(), en.tolist()):          # merge pieces of one breath (gaps <= 60 ms)
        if runs and s - runs[-1][1] <= 6 and not voiced[runs[-1][1]:s].any():
            runs[-1][1] = t
        else:
            runs.append([s, t])
    keep = []
    for s, t in runs:
        if 15 <= t - s <= 100:
            s2, t2 = max(0, s - 4), min(nb, t + 4)          # quiet onset / tail of the breath too
            while s2 < s and voiced[s2]:
                s2 += 1
            while t2 > t and voiced[t2 - 1]:
                t2 -= 1
            keep.append((s2, t2))
    if not keep:
        return x, 0, None
    g = np.zeros(nb)
    for s, t in keep:
        g[s:t] = BREATH_DB
    k = np.hanning(5)                                  # ~20 ms ramps, no clicks
    g = np.convolve(g, k / k.sum(), mode="same")
    gs = dsp.undb(np.interp(np.arange(len(m)), np.arange(nb) * hop + hop / 2, g))
    L.log(f"{name}: smart – {len(keep)} breaths turned down", tag="smart")
    mask = (np.log10(np.maximum(gs, 1e-9)) * 20 / BREATH_DB).astype(np.float32)     # 0 = untouched … 1 = breath
    return (x * gs[:, None].astype(np.float32)).astype(np.float32), len(keep), mask


def breaths_post(x, mask):
    """Second step after compression: the same breaths down by BREATH_POST_DB (follows the same smooth curve)."""
    if mask is None:
        return x
    return (x * dsp.undb(BREATH_POST_DB * mask)[:, None]).astype(np.float32)


def _pitch_hop(m, fs):
    from .vocal import detect_pitch
    return detect_pitch(m, fs, hop_s=0.01)


def report_data(path, preset_key, fs_target, manual=None, smart=True, name=""):
    """Process-pool job for the SMART REPORT of one vocal: what was measured, what adapt() changed, loudness and
    true peak before (recording) / after (Smart-processed dry track, from the render cache). Plain dict."""
    from . import vocal as V
    x, fs = V.load_vocal(path, fs_target)
    a = analyze_vocal(x, fs)
    p = V.get_preset(preset_key, manual)
    notes = adapt(p, a)[1] if smart else []
    before = dict(lufs=float(dsp.integrated_lufs(x, fs)), tp=float(dsp.true_peak_db(x)))
    seconds = len(x) / fs
    del x
    dry, _wet, _d = V.render_track(path, preset_key, fs_target, manual, smart=smart)
    import soundfile as sf
    y, yfs = sf.read(dry, dtype="float32", always_2d=True)
    after = dict(lufs=float(dsp.integrated_lufs(y, yfs)), tp=float(dsp.true_peak_db(y)))
    clean = {k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in a.items()}
    if not clean.get("silent"):                       # report: count only flat (real) clipping, not smooth tops
        xx, _f = V.load_vocal(path, fs_target)
        pk = float(np.abs(xx).max())
        n = sum(len(flat_runs(xx[:, c], pk * 0.995)) for c in range(xx.shape[1])) if pk > 0.5 else 0
        clean["clip_runs"] = n if n >= 3 else 0
        del xx
    return dict(name=name or os.path.basename(path), a=clean, notes=notes, before=before, after=after, seconds=seconds,
                preset=preset_key, smart_off=not smart)
