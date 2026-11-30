"""Mastering Doctor: one diagnostic engine for finished songs (Album, Export check) and raw vocals (Vocals).

Principles
- A finding needs evidence: a deviation must be outside a WIDE "normal" window (not a neutral target) and
  persistent – present in most active parts of the song, not only in one section (arrangement = character).
- Character is not a defect: strong bass, compression, saturation or wide stereo are reported at most as "info".
- Only fixes that are safe and bounded are offered (DC, inverted channel, clipped peaks, sub-sonic rumble,
  out-of-phase bass, L/R imbalance, gentle ≤2 dB EQ cuts). Everything is rendered to a NEW file in the cache,
  level-matched to the original; the original is never touched and the fix can be undone.
- A correct recording gets "no changes recommended".
Pure functions, deterministic, safe to run in the process pool."""
import hashlib
import os

import numpy as np
from scipy import signal

from . import analysis as A
from . import dsp
from . import smart as SM
from .common import atomic_write
from .. import log as L

CACHE = os.path.join(os.path.expanduser("~/.cache"), "linux-project-mastering-audio", "doctor")
VERSION = 1

# wide windows of finished commercial mixes (dB, relative measures as in smart.py) – outside = suspicious
# (pink noise = 0 everywhere; commercial mixes sit around it, bass-heavy genres up to ~+10)
MIX = dict(bass=(-6.0, 10.0), mud=(-5.0, 6.0), harsh=(-9.0, 4.0), air=(-20.0, 0.0))
# raw vocal recordings
VOC = dict(bass=(-30.0, -2.0), mud=(-2.0, 12.0), harsh=(-16.0, 0.0), air=(-28.0, -6.0))
PERSIST = 0.7           # share of active segments that must show the deviation
EQ_MAX = 2.0            # max EQ cut by the Doctor (dB) – a mastering-sized move
SEVERITY = ("ok", "info", "fix", "warn")


def _band(spec, lo, hi):
    return SM._band_db(spec, lo, hi)


def _tone(spec):
    return dict(bass=_band(spec, 40, 160) - _band(spec, 200, 5000),
                mud=_band(spec, 200, 500) - _band(spec, 1000, 3150),
                harsh=_band(spec, 2500, 5000) - _band(spec, 500, 1600),
                air=_band(spec, 8000, 12500) - _band(spec, 1000, 4000))


def analyze(x, fs):
    """All measurements as plain floats (no decisions here)."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    m = {"seconds": len(x) / fs, "fs": fs}
    m["lufs"] = dsp.integrated_lufs(x, fs)
    m["silent"] = m["lufs"] < -60 or len(x) < fs
    if m["silent"]:
        return m
    m["tp"] = dsp.true_peak_db(x)
    m["peak"] = dsp.db(float(np.abs(x).max()) + 1e-12)
    m["lra"] = dsp.loudness_range(x, fs)
    st = dsp.short_term(x, fs, 0.5)
    st = st[st > -60]
    m["plr"] = m["tp"] - (float(np.percentile(st, 95)) if st.size else m["lufs"])   # peak vs loud parts
    thr = float(np.abs(x).max()) * (1 - 1e-4)        # digital clipping = identical samples (not saturation)
    runs = sum(len(SM._clip_runs(x[:, c], thr)) for c in range(2)) if thr > 0.5 else 0
    m["clips_per_min"] = runs / max(m["seconds"] / 60, 1 / 60)
    m["clip_runs"] = runs
    m["dc"] = float(np.abs(x.mean(axis=0)).max())
    # stereo
    l, r = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64)
    m["mono_file"] = bool(np.allclose(l, r, atol=1e-6))
    m["corr"] = 1.0 if m["mono_file"] or l.std() < 1e-7 or r.std() < 1e-7 else float(np.corrcoef(l[::2], r[::2])[0, 1])
    sos = signal.butter(4, 120, "lowpass", fs=fs, output="sos")
    ll, rl = signal.sosfilt(sos, l[::1]), signal.sosfilt(sos, r[::1])
    m["corr_low"] = 1.0 if m["mono_file"] or ll.std() < 1e-6 or rl.std() < 1e-6 else \
        float(np.corrcoef(ll[::4], rl[::4])[0, 1])
    hs = signal.butter(2, 250, "highpass", fs=fs, output="sos")
    lh, rh = signal.sosfilt(hs, l[::2]), signal.sosfilt(hs, r[::2])
    m["corr_hi"] = 1.0 if m["mono_file"] or lh.std() < 1e-7 or rh.std() < 1e-7 else float(np.corrcoef(lh, rh)[0, 1])
    mono = np.repeat(((l + r) / 2)[:, None], 2, axis=1).astype(np.float32)
    m["mono_loss"] = m["lufs"] - dsp.integrated_lufs(mono, fs)
    m["balance"] = dsp.db(np.sqrt((l ** 2).mean()) + 1e-12) - dsp.db(np.sqrt((r ** 2).mean()) + 1e-12)
    # tonal balance: whole song + share of active 8 s segments that deviate the same way
    fr = np.asarray(A.band_frames(x, fs, hop_s=0.1, win_s=0.2), dtype=np.float32)
    spec = A.average_spectrum(fr)
    m.update(_tone(spec))
    mo = x.mean(axis=1).astype(np.float64)[::4]          # 12 kHz is plenty for < 125 Hz
    fs4 = fs / 4
    sub = signal.sosfilt(signal.butter(4, 30, "lowpass", fs=fs4, output="sos"), mo)
    bas = signal.sosfilt(signal.butter(2, [40, 125], "bandpass", fs=fs4, output="sos"), mo)
    m["sub"] = dsp.db(sub.std() + 1e-12) - dsp.db(bas.std() + 1e-12)        # rumble below 30 Hz vs the bass
    seg = 80
    segs = []
    tot = 10 * np.log10((10 ** (fr / 10)).sum(axis=1) + 1e-12)
    loud = tot > tot.max() - 20
    for s in range(0, len(fr) - seg // 2, seg):
        sel = loud[s:s + seg]
        if sel.sum() >= seg // 3:
            segs.append(_tone(A.average_spectrum(fr[s:s + seg][sel])))
    m["segments"] = segs
    return m


def _persist(m, key, lo, hi):
    """Share of segments outside [lo, hi] on the same side as the whole song."""
    segs = m.get("segments") or []
    if not segs:
        return 1.0
    v = m[key]
    side = (lambda s: s[key] > hi) if v > hi else (lambda s: s[key] < lo)
    return sum(1 for s in segs if side(s)) / len(segs)


def diagnose(m, context="album"):
    """Findings: list of dict(key, sev, value, normal, why, action, fix). fix = dict for render() or None."""
    out = []

    def add(key, sev, value, normal, why, action="", fix=None):
        out.append(dict(key=key, sev=sev, value=value, normal=normal, why=why, action=action, fix=fix))
    if m.get("silent"):
        add("silent", "warn", f"{m['lufs']:.1f} LUFS", "> −60 LUFS", "silent_why")
        return out
    vocal = context == "vocal"
    W = VOC if vocal else MIX
    # --- signal problems (defects, never character)
    if m["dc"] > 0.003:
        add("dc", "fix", f"{m['dc'] * 100:.2f} %", "< 0.3 %", "dc_why", "dc_act", {"dc": True})
    if m["corr_hi"] < -0.5:                  # whole channel inverted (not only the bass)
        add("polarity", "fix", f"{m['corr']:+.2f}", "> 0", "polarity_why", "polarity_act", {"polarity": True})
    if m["clip_runs"] >= 3 and m["clips_per_min"] >= 1:
        add("clip", "fix", f"{m['clip_runs']}", "0", "clip_why", "clip_act", {"declip": True})
    elif m["clip_runs"]:
        add("clip", "info", f"{m['clip_runs']}", "0", "clip_few_why")
    if not vocal:
        if m["tp"] > -1.0:
            add("tp", "info", f"{m['tp']:+.1f} dBTP", "≤ −1 dBTP", "tp_why", "tp_act")
        # --- stereo / mono
        if m["corr_hi"] >= -0.5:
            if m["corr_low"] < 0.3 and not m["mono_file"]:
                add("bass_phase", "fix", f"{m['corr_low']:+.2f}", "> 0.3", "bass_phase_why", "bass_phase_act",
                    {"mono_below": 120.0})
            if m["mono_loss"] > 3.0:
                add("mono", "warn", f"−{m['mono_loss']:.1f} dB", "< 3 dB", "mono_why")
            elif m["corr"] < 0.2 and not m["mono_file"]:
                add("wide", "info", f"{m['corr']:+.2f}", "0.2–1", "wide_why")
        if abs(m["balance"]) > 3.0:
            g = float(np.clip(-m["balance"] / 2, -1.5, 1.5))
            add("balance", "fix", f"{m['balance']:+.1f} dB", "±3 dB", "balance_why", "balance_act", {"balance": g})
    # --- low end: rumble is a defect, strong bass is character
    if m["sub"] > -4 and not vocal:
        add("sub", "fix", f"{m['sub']:+.1f} dB", "< −4 dB", "sub_why", "sub_act", {"hp": 28.0})
    lo, hi = W["bass"]
    if m["bass"] > hi:
        p = _persist(m, "bass", lo, hi)
        if vocal:
            add("bass", "info", f"{m['bass']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "vbass_why", "smart_act")
        elif m["bass"] > hi + 2 and p >= PERSIST:
            g = -float(np.clip((m["bass"] - hi) * 0.5, 0.5, EQ_MAX))
            add("bass", "fix", f"{m['bass']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "bass_why", "eq_act",
                {"eq": [("low", 100, round(g, 1), 0.7)]})
        else:
            add("bass", "info", f"{m['bass']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "bass_char_why")
    elif m["bass"] < lo:
        add("thin", "info", f"{m['bass']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "thin_why")
    for key, f0, q in (("mud", 300, 1.0), ("harsh", 3500, 1.2)):
        lo, hi = W[key]
        if m[key] > hi:
            p = _persist(m, key, lo, hi)
            if vocal:
                add(key, "info", f"{m[key]:+.1f}", f"{lo:+.0f}…{hi:+.0f}", f"v{key}_why", "smart_act")
            elif p >= PERSIST:
                g = -float(np.clip((m[key] - hi) * 0.5, 0.5, EQ_MAX))
                add(key, "fix", f"{m[key]:+.1f}", f"{lo:+.0f}…{hi:+.0f}", f"{key}_why", "eq_act",
                    {"eq": [("peak", f0, round(g, 1), q)]})
            else:
                add(key, "info", f"{m[key]:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "section_why")
    lo, hi = W["air"]
    if m["fs"] >= 32000:
        if m["air"] > hi + 3 and _persist(m, "air", lo, hi) >= PERSIST and not vocal:
            g = -float(np.clip((m["air"] - hi - 3) * 0.5, 0.5, EQ_MAX))
            add("bright", "fix", f"{m['air']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "bright_why", "eq_act",
                {"eq": [("high", 10000, round(g, 1), 0.7)]})
        elif m["air"] > hi:
            add("bright", "info", f"{m['air']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "bright_char_why")
        elif m["air"] < lo:
            add("dull", "info", f"{m['air']:+.1f}", f"{lo:+.0f}…{hi:+.0f}", "dull_why")
    # --- dynamics (never "fixed": compression is a choice, over-compression cannot be undone)
    if not vocal:
        if m["plr"] < 5.0:
            add("squashed", "warn", f"PLR {m['plr']:.1f} dB", "PLR > 7 dB", "squashed_why", "squashed_act")
        elif m["plr"] < 7.0:
            add("dense", "info", f"PLR {m['plr']:.1f} dB", "PLR > 7 dB", "dense_why")
        elif m["lra"] > 15.0:
            add("dynamic", "info", f"LRA {m['lra']:.1f} LU", "≤ 15 LU", "dynamic_why", "dynamic_act")
        # --- loudness (normalization sets it – info only)
        if m["lufs"] < -30:
            add("quiet", "info", f"{m['lufs']:.1f} LUFS", "> −30 LUFS", "quiet_why", "quiet_act")
    else:
        if m["lufs"] < -40:
            add("vquiet", "warn", f"{m['lufs']:.1f} LUFS", "> −40 LUFS", "vquiet_why")
        if m["peak"] > -0.1 and not m["clip_runs"]:
            add("vhot", "info", f"{m['peak']:.1f} dBFS", "< −0.1 dBFS", "vhot_why")
    if not [f for f in out if f["sev"] in ("fix", "warn")]:
        add("all_ok", "ok", "", "", "ok_why")
    return out


def fixes_of(findings):
    """Merges the recommended fixes into one recipe."""
    r = {"eq": []}
    for f in findings:
        if f["sev"] == "fix" and f["fix"]:
            for k, v in f["fix"].items():
                if k == "eq":
                    r["eq"] += v
                else:
                    r[k] = v
    if not r["eq"]:
        r.pop("eq")
    return r


def apply_fixes(x, fs, fx, name=""):
    """Applies a recipe (order: DC, polarity, de-clip, balance, rumble, bass mono, EQ) and level-matches."""
    x = np.array(x, dtype=np.float32, copy=True)
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    l0 = dsp.integrated_lufs(x, fs)
    if fx.get("dc"):
        x -= x.mean(axis=0, keepdims=True)
    if fx.get("polarity"):
        x[:, 1] = -x[:, 1]
    if fx.get("declip"):
        x = SM.repair(x, fs, {"clip_runs": 1, "corr": 1.0}, name)
    if fx.get("balance"):
        g = fx["balance"]
        x[:, 0] *= dsp.undb(g)
        x[:, 1] *= dsp.undb(-g)
    if fx.get("hp"):
        x = signal.sosfiltfilt(signal.butter(2, fx["hp"], "highpass", fs=fs, output="sos"), x, axis=0) \
            .astype(np.float32)          # zero-phase: no phase shift of the bass
    if fx.get("mono_below"):
        mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
        side = signal.sosfiltfilt(signal.butter(4, fx["mono_below"], "highpass", fs=fs, output="sos"), side)
        x = np.stack([mid + side, mid - side], axis=1).astype(np.float32)
    if fx.get("eq"):
        x = dsp.apply_sos(x, dsp.eq_chain(fs, fx["eq"]))
    tp_in = dsp.true_peak_db(x) if fx.get("glue") else None
    if fx.get("glue"):                  # Smart Reference Matching: gentle, slow-attack glue (keeps the transients)
        thr, ratio = fx["glue"]
        lw = dsp.integrated_lufs(x, fs)
        if lw > -69:
            g = dsp.undb(-14.0 - lw)
            x, _gr = dsp.compressor((x * g).astype(np.float32), fs, thr, ratio, 30.0, 250.0, knee_db=8.0)
            x = (x / g).astype(np.float32)
    if fx.get("width"):                 # Smart Reference Matching: side gain above 120 Hz (zero-phase, bass untouched)
        mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
        hi = signal.sosfiltfilt(signal.butter(2, 120, "highpass", fs=fs, output="sos"), side)
        side = side + (dsp.undb(fx["width"]) - 1.0) * hi
        x = np.stack([mid + side, mid - side], axis=1).astype(np.float32)
    l1 = dsp.integrated_lufs(x, fs)
    if l0 > -69 and l1 > -69:
        x = (x * dsp.undb(l0 - l1)).astype(np.float32)      # same loudness: fair before/after
    if tp_in is not None and dsp.true_peak_db(x) > tp_in + 0.1:
        x, _gr = dsp.limiter(x, fs, ceiling_db=min(tp_in, 0.0) if tp_in > -0.5 else tp_in)   # glue + make-up
        x = np.asarray(x, dtype=np.float32)                 # must not raise the peaks (or add overs) of the source
    L.log(f"{name}: doctor – applied {', '.join(sorted(fx))}", tag="doctor")
    return x


def check_path(path, context="album"):
    """Process-pool job: (measurements, findings, recipe)."""
    from .common import load
    x, fs = load(path)
    m = analyze(x, fs)
    f = diagnose(m, context)
    m.pop("segments", None)
    L.log(f"{os.path.basename(path)}: doctor – " + ", ".join(f"{d['key']}:{d['sev']}" for d in f), tag="doctor")
    return m, f, fixes_of(f)


def fix_out_path(path, recipe):
    """Cache location of the corrected copy for (file, recipe) – the same for fix_path and SMART AUTO (0.29)."""
    tag = "|g2" if recipe.get("glue") else ""          # glue peak guard (0.27) – older recipes keep their keys

    def tup(v):                                         # a recipe read back from the project (JSON lists) = same key
        return tuple(tup(i) for i in v) if isinstance(v, (list, tuple)) else v
    items = sorted((k, [tup(e) for e in v] if k == "eq" else (list(v) if k == "glue" else v)) for k, v in recipe.items())
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|{items}|v{VERSION}{tag}".encode()).hexdigest()[:16]
    return os.path.join(CACHE, key, os.path.splitext(os.path.basename(path))[0] + ".wav")


def fix_path(path, recipe, fixed_keys=()):
    """Process-pool job: renders the corrected copy into the cache (same file stem, WAV float) and re-checks it.
    Returns (fixed path, measurements after, findings after)."""
    from .common import load
    out = fix_out_path(path, recipe)
    d = os.path.dirname(out)
    x, fs = load(path)
    if not os.path.exists(out):
        os.makedirs(d, exist_ok=True)
        atomic_write(out, apply_fixes(x, fs, recipe, os.path.basename(path)), fs, "FLOAT")
    y, fs = load(out)
    m = analyze(y, fs)
    f = diagnose(m, "album")
    for d in f:                          # what was already corrected (within the safe limit) is not "fix" again
        if d["key"] in fixed_keys and d["sev"] == "fix":
            d.update(sev="info", why="limited_why", action="", fix=None)
    if not [d for d in f if d["sev"] in ("fix", "warn")] and not [d for d in f if d["key"] == "all_ok"]:
        f.append(dict(key="all_ok", sev="ok", value="", normal="", why="ok_why", action="", fix=None))
    m.pop("segments", None)
    return out, m, f


def lufs_of(path):
    from .common import load
    x, fs = load(path)
    return dsp.integrated_lufs(x, fs)
