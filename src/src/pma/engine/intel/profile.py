"""MaterialProfile – one measurement of one file, shared by every SMART module and by the charts.

core   = refmatch.profile (loudness, 6 tone zones + sections, crest, width, corr, transients, confidence) –
         same function, same cache file, so Smart Reference Matching is unchanged
facets = small chart data from real measurements, computed together with one decode:
  spectrum : 1/3-octave average (analysis.BANDS, 25 Hz – 20 kHz), dB
  wave     : waveform envelope, min/max per column (≤ WAVE_COLS), both channels merged
  loudness : short-term LUFS (3 s) every LOUD_HOP s + integrated, LRA, true peak
  stereo   : L/R correlation and side/mid ratio per STEREO_HOP s (mono -> corr 1, width 0)
Cache: CACHE_ROOT/intel/<fingerprint>.json – fingerprint = path + mtime_ns + size + VERSION (as refmatch).
Only numbers are stored (a 6-min song ≈ 60 kB), never a copy of the audio.
"""
import hashlib
import json
import os

import numpy as np

from .. import analysis as A
from .. import dsp
from .. import refmatch as RM
from ..common import CACHE_ROOT, atomic_json, touch
from .types import SmartError

VERSION = 2            # 2: waveform = per-channel peaks, stereo mono_loss
CACHE = os.path.join(CACHE_ROOT, "intel")
FACETS = ("spectrum", "wave", "loudness", "stereo")
WAVE_COLS = 2000
LOUD_HOP = 0.5
STEREO_HOP = 1.0
_MAX_POINTS = 4000


def fingerprint(path):
    st = os.stat(path)
    return hashlib.sha1(f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|i{VERSION}".encode()).hexdigest()[:20]


def _cache_path(path):
    return os.path.join(CACHE, fingerprint(path) + ".json")


def _r(a, nd=2):
    return [None if not np.isfinite(v) else round(float(v), nd) for v in np.asarray(a, dtype=np.float64)]


def _wave(x):
    """Envelope for drawing: per column the lowest / highest sample of ANY channel (true peaks of the file,
    a channel in opposite phase is not averaged away) + RMS per column."""
    n = len(x)
    cols = max(1, min(WAVE_COLS, n))
    if not n:
        return dict(min=[0.0], max=[0.0], rms=[0.0], cols=1)
    edges = np.linspace(0, n, cols + 1).astype(np.int64)[:-1]
    lo = np.minimum.reduceat(x.min(axis=1), edges)
    hi = np.maximum.reduceat(x.max(axis=1), edges)
    sq = np.add.reduceat((x.astype(np.float64) ** 2).mean(axis=1), edges)
    cnt = np.diff(np.append(edges, n))
    return dict(min=_r(lo, 4), max=_r(hi, 4), rms=_r(np.sqrt(sq / np.maximum(cnt, 1)), 4), cols=int(cols))


def _stereo_curve(x, fs):
    if x.shape[1] < 2:
        return dict(hop=STEREO_HOP, corr=[], width=[], mono=True, mono_loss=0.0)
    hop = max(1, int(fs * STEREO_HOP))
    corr, width = [], []
    for s in range(0, len(x) - hop + 1, hop):
        l, r = x[s:s + hop, 0].astype(np.float64), x[s:s + hop, 1].astype(np.float64)
        el, er = float(np.dot(l, l)), float(np.dot(r, r))
        if el < 1e-9 or er < 1e-9:
            corr.append(None)
            width.append(None)
            continue
        corr.append(round(float(np.dot(l, r) / np.sqrt(el * er)), 3))
        mid, side = l + r, l - r
        width.append(round(float(np.dot(side, side) / max(np.dot(mid, mid), 1e-12)), 3))
    mono = bool(np.allclose(x[:, 0], x[:, 1], atol=1e-6))
    l0 = dsp.integrated_lufs(x, fs)
    ms = np.repeat(x.mean(axis=1, keepdims=True), 2, axis=1)
    loss = float(l0 - dsp.integrated_lufs(ms, fs)) if l0 > -69 else 0.0      # level lost when summed to mono
    return dict(hop=STEREO_HOP, corr=corr, width=width, mono=mono, mono_loss=round(loss, 2))


def measure_facets(x, fs):
    """All chart facets from already loaded audio (no second decode)."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    spec = A.average_spectrum(A.band_frames(x, fs, 0.1, 0.4))
    st = dsp.short_term(x, fs, LOUD_HOP)
    lufs = dsp.integrated_lufs(x, fs)
    try:
        lra = float(dsp.loudness_range(x, fs))
    except Exception:  # noqa: BLE001  (very short / silent material)
        lra = 0.0
    return dict(
        spectrum=dict(bands=_r(A.BANDS, 1), db=_r(spec)),
        wave=_wave(x),
        loudness=dict(hop=LOUD_HOP, short=_r(np.maximum(st, -70.0)), integrated=round(float(lufs), 2),
                      lra=round(lra, 2), true_peak=round(float(dsp.true_peak_db(x)), 2)),
        stereo=_stereo_curve(x, fs),
    )


def validate(p):
    """Checks a profile read from disk; anything incomplete or inconsistent -> SmartError."""
    if not isinstance(p, dict) or p.get("version") != VERSION:
        raise SmartError("profile: wrong version")
    f = p.get("facets")
    if not isinstance(f, dict) or set(FACETS) - set(f):
        raise SmartError("profile: missing facets")
    sp = f["spectrum"]
    if len(sp.get("bands", [])) != len(sp.get("db", [])) or not sp["bands"]:
        raise SmartError("profile: spectrum length mismatch")
    w = f["wave"]
    if len(w.get("min", [])) != len(w.get("max", [])):
        raise SmartError("profile: waveform length mismatch")
    for k, arr in (("wave", w["min"]), ("loudness", f["loudness"].get("short", [])),
                   ("stereo", f["stereo"].get("corr", []))):
        if not isinstance(arr, list) or len(arr) > max(_MAX_POINTS, WAVE_COLS):
            raise SmartError(f"profile: {k} too large or invalid")
    if not isinstance(p.get("core"), dict) or "lufs" not in p["core"]:
        raise SmartError("profile: missing core")
    return p


def _thin(a, n=_MAX_POINTS, worst=np.nanmax):
    """Long files: keep at most n points (max per group) so the profile stays small."""
    if len(a) <= n:
        return a
    k = int(np.ceil(len(a) / n))
    v = np.array([np.nan if i is None else i for i in a], dtype=np.float64)
    v = np.pad(v, (0, (-len(v)) % k), constant_values=np.nan).reshape(-1, k)
    with np.errstate(all="ignore"):
        return _r(worst(v, axis=1), 3)


def build(path):
    """Pool job (module level): one decode -> core (refmatch profile, written to its own cache) + facets."""
    x, fs = A._load_any(path)
    return build_signal(x, fs, path)


def build_signal(x, fs, path):
    """build() on already loaded audio (the decision engine decodes once and shares the signal)."""
    rk = RM._key(path)
    core = None
    if os.path.exists(rk):
        try:
            with open(rk) as f:
                core = json.load(f)
            if core.get("version") != RM.VERSION:
                core = None
        except (OSError, ValueError):
            core = None
    if core is None:
        core = RM.profile_signal(x, fs, path)
        try:
            os.makedirs(RM.CACHE, exist_ok=True)
            atomic_json(rk, core)
        except OSError:
            pass
    fc = measure_facets(x, fs)
    fc["loudness"]["short"] = _thin(fc["loudness"]["short"])
    fc["stereo"]["corr"] = _thin(fc["stereo"]["corr"], worst=np.nanmin)    # keep the worst (lowest) correlation
    fc["stereo"]["width"] = _thin(fc["stereo"]["width"])
    for k in ("min", "max", "rms"):
        fc["wave"][k] = fc["wave"][k][:WAVE_COLS]
    return dict(version=VERSION, fs=int(fs), seconds=float(core.get("seconds", 0.0)), core=core, facets=fc)


def store(path, p):
    """Writes a profile measured elsewhere (build_signal) into the cache."""
    p = validate(json.loads(json.dumps(p)))
    try:
        os.makedirs(CACHE, exist_ok=True)
        atomic_json(_cache_path(path), p)
    except OSError:
        pass
    return p


def load(path, use_cache=True):
    """MaterialProfile dict for path (cached). Corrupt / old cache entries are rebuilt, never trusted."""
    cp = _cache_path(path)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp) as f:
                p = validate(json.load(f))
            touch(cp)
            return p
        except (OSError, ValueError, SmartError, KeyError, TypeError):
            pass
    p = json.loads(json.dumps(build(path)))
    validate(p)
    try:
        os.makedirs(CACHE, exist_ok=True)
        atomic_json(cp, p)
    except OSError:
        pass
    return p


def cached(path):
    """The profile only if it is already measured (GUI: show charts without blocking), else None."""
    try:
        cp = _cache_path(path)
        with open(cp) as f:
            return validate(json.load(f))
    except (OSError, ValueError, SmartError, KeyError, TypeError):
        return None
