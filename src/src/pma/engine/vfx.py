"""Vocal insert effects (1.2.0): non-destructive edit op on a processed vocal.

Op (JSON-safe list, lives in VTrack.ops / Clip.ops next to silence/paste/trim/clean/scratch):
    ["fx", a, b, kind, params, fx_id]
a, b   – range in the track's own time (s, no offset); b None = up to the end of the track (whole vocal).
kind   – one of KINDS; params – dict (missing keys -> DEFAULTS); fx_id – stable id (edit / remove by id).

The effect is ADDED to the processed (dry) vocal: the original audio and the dry signal inside the range stay
untouched, the effect signal comes from the range only and may ring past it (echo / reverb / tape echo tail,
written after b and extending the file when needed) or swell before it (reverse reverb, written before a).
The input is faded over 5 ms at the range edges and every truncated tail is faded out -> no clicks.
On the preset "wet" file the op only pads to the same length and (preset_fx == "duck") lowers the preset's own
reverb / echo around the range, so a preset delay (RAP, STUDIO…) is not doubled on top of the inserted one."""
import uuid

import numpy as np
from scipy import signal

VERSION = 1
TIME_KINDS = ("echo", "reverb", "reverse_reverb", "tape_echo")      # tail past b / swell before a
INSERT_KINDS = ("distortion", "lofi", "pitch", "doubler", "stutter", "telephone")   # inside [a, b) only
KINDS = TIME_KINDS + INSERT_KINDS                   # menu order = ORDER
ORDER = ("echo", "reverb", "telephone", "distortion", "tape_echo", "reverse_reverb", "lofi", "pitch", "doubler",
         "stutter")
NEEDS_RANGE = ("stutter",)                          # a whole-vocal stutter makes no sense -> needs a selection
XFADE_S = 0.010                                     # insert effects blend in / out over 10 ms
MAX_TAIL_S = 10.0
EDGE_S = 0.005                                      # input fade at the range edges
END_FADE_S = 0.05                                   # fade of a truncated tail
DUCK_TAIL_S = 0.5                                   # preset wet lowered this long after b
DUCK_FADE_S = 0.06
DUCK_DB = -60.0

DEFAULTS = {
    "echo": dict(time_ms=375.0, feedback=0.35, pingpong=False, tone_hz=4500.0, mix=0.5, preset_fx="duck"),
    "tape_echo": dict(time_ms=320.0, feedback=0.45, wow=0.3, drive=0.4, tone_hz=3200.0, mix=0.5, preset_fx="duck"),
    "reverb": dict(size_s=1.8, predelay_ms=30.0, damp_hz=6000.0, mix=0.35, preset_fx="duck"),
    "reverse_reverb": dict(size_s=1.5, damp_hz=6000.0, mix=0.5, preset_fx="duck"),
    "distortion": dict(drive=0.5, tone_hz=6000.0, mix=0.6),
    "lofi": dict(bits=8.0, rate_hz=8000.0, mix=0.8),
    "pitch": dict(semitones=-5.0, mix=1.0),
    "doubler": dict(voices=2.0, detune_cents=12.0, delay_ms=22.0, width=0.8, mix=0.5),
    "stutter": dict(slice_ms=125.0, repeats=4.0, gate=0.8, mix=1.0),
    "telephone": dict(low_hz=400.0, high_hz=3400.0, drive=0.3, mix=1.0),
}
for _d in DEFAULTS.values():
    _d["on"] = True                                 # switched off = kept in the project, not heard
LIMITS = {                                          # (min, max) – values outside are clamped, never rejected
    "time_ms": (20.0, 2000.0), "feedback": (0.0, 0.9), "tone_hz": (800.0, 12000.0), "mix": (0.0, 1.0),
    "wow": (0.0, 1.0), "drive": (0.0, 1.0), "size_s": (0.2, 6.0), "predelay_ms": (0.0, 200.0),
    "damp_hz": (1000.0, 16000.0), "bits": (3.0, 16.0), "rate_hz": (2000.0, 24000.0), "semitones": (-12.0, 12.0),
    "voices": (1.0, 3.0), "detune_cents": (0.0, 40.0), "delay_ms": (5.0, 60.0), "width": (0.0, 1.0),
    "slice_ms": (30.0, 500.0), "repeats": (2.0, 16.0), "gate": (0.2, 1.0), "low_hz": (100.0, 1500.0),
    "high_hz": (1500.0, 8000.0),
}


def new_id():
    return "fx" + uuid.uuid4().hex[:12]


def norm_params(kind, params=None):
    """Defaults + clamped values; unknown keys dropped (older/newer projects stay loadable)."""
    out = dict(DEFAULTS[kind])
    for k, v in (params or {}).items():
        if k not in out:
            continue
        if k in LIMITS:
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            lo, hi = LIMITS[k]
            v = min(hi, max(lo, v))
        elif k in ("pingpong", "on"):
            v = bool(v)
        elif k == "preset_fx":
            v = "keep" if v == "keep" else "duck"
        out[k] = v
    return out


def make_op(kind, a=0.0, b=None, params=None, fx_id=None):
    if kind not in KINDS:
        raise ValueError(f"unknown effect {kind!r}")
    a = max(0.0, float(a or 0.0))
    if b is None and kind in NEEDS_RANGE:
        raise ValueError("effect needs a selection")
    if b is not None:
        b = float(b)
        if b <= a:
            raise ValueError("empty effect range")
    return ["fx", a, b, kind, norm_params(kind, params), fx_id or new_id()]


def valid(op):
    """Saved op -> normalized op or None (unknown effect / broken entry: dropped on load, never crashes)."""
    try:
        if op[0] != "fx" or len(op) < 6 or op[3] not in KINDS or not isinstance(op[5], str) or not op[5]:
            return None
        return make_op(op[3], op[1], op[2], op[4] if isinstance(op[4], dict) else {}, op[5])
    except (TypeError, ValueError, IndexError):
        return None


def is_fx(op):
    return bool(op) and op[0] == "fx"


def find(ops, fx_id):
    for i, op in enumerate(ops):
        if is_fx(op) and op[5] == fx_id:
            return i
    return -1


# ------------------------------------------------------------------ geometry
def _range(op, fs, n):
    i0 = min(n, max(0, int(round(op[1] * fs))))
    i1 = n if op[2] is None else min(n, max(i0, int(round(op[2] * fs))))
    return i0, i1


def _echo_tail_n(p, fs):
    d = p["time_ms"] / 1000.0
    fb = p["feedback"]
    reps = 1 if fb <= 0.001 else min(64, int(np.ceil(np.log(0.01) / np.log(fb))) + 1)
    return int(min(MAX_TAIL_S, d * reps + (0.3 if "wow" in p else 0.05)) * fs)


def extent(op, fs, n):
    """(start, end) sample indices the effect writes to – start may be < range start (swell), end > n (tail)."""
    i0, i1 = _range(op, fs, n)
    p = op[4]
    k = op[3]
    if k in INSERT_KINDS or not p.get("on", True):
        return i0, i1
    if k in ("echo", "tape_echo"):
        return i0, i1 + _echo_tail_n(p, fs)
    if k == "reverb":
        return i0, i1 + int(min(MAX_TAIL_S, p["size_s"] + p["predelay_ms"] / 1000.0) * fs)
    return max(0, i0 - int(min(MAX_TAIL_S, p["size_s"]) * fs)), i1          # reverse reverb: swell before


def protect_range(op, fs, n):
    """Samples Smart Cleanup must leave alone after this op (n = length before the op).
    Range effect: everything it writes (swell + range + tail). Whole-vocal effect: only the tail past the end
    (otherwise cleanup could never mute anything in that vocal)."""
    if op[3] in INSERT_KINDS or not op[4].get("on", True):
        return (0, 0)                                    # nothing written outside the range – normal cleanup
    st, en = extent(op, fs, n)
    return (n, max(n, en)) if op[2] is None else (st, en)


# ------------------------------------------------------------------ DSP
def _src(x, i0, i1, fs):
    s = x[i0:i1].mean(axis=1).astype(np.float64)
    f = min(int(EDGE_S * fs), len(s) // 2)
    if f:
        r = np.sin(np.linspace(0, np.pi / 2, f)) ** 2
        s[:f] *= r
        s[-f:] *= r[::-1]
    return s


def _lp(fs, hz):
    return signal.butter(1, min(hz, fs * 0.45), "lowpass", fs=fs, output="sos")


def _echo(s, fs, p, total):
    """Feedback delay line: repeat k = delayed, darker copy of repeat k-1; first repeat at full level."""
    d = int(fs * p["time_ms"] / 1000)
    bp = signal.butter(2, [150, min(9000, fs * 0.45)], "bandpass", fs=fs, output="sos")
    lp = _lp(fs, p["tone_hz"])
    cur = signal.sosfilt(bp, s)
    out = np.zeros((total, 2))
    g, k = 1.0, 0
    while g >= 0.01:
        k += 1
        a = k * d
        if a >= total:
            break
        seg = cur[:total - a] * g
        if p["pingpong"]:
            out[a:a + len(seg), k % 2] += seg
        else:
            out[a:a + len(seg)] += seg[:, None] * 0.7071
        cur = signal.sosfilt(lp, cur)
        g *= p["feedback"]
        if p["feedback"] <= 0.001:
            break
    return out


def _tape(s, fs, p, total):
    """Tape echo: modulated delay (wow + flutter), soft saturation and a darker loop on every repeat."""
    d = fs * p["time_ms"] / 1000
    lp = _lp(fs, p["tone_hz"])
    hp = signal.butter(1, 120, "highpass", fs=fs, output="sos")
    n = np.arange(total, dtype=np.float64)
    w = p["wow"]
    dly = d * (1 + w * (0.006 * np.sin(2 * np.pi * 0.55 * n / fs) + 0.0015 * np.sin(2 * np.pi * 6.3 * n / fs + 1.1)))
    drive = 1.0 + 4.0 * p["drive"]
    cur = np.zeros(total)
    cur[:len(s)] = s
    out = np.zeros(total)
    g = 1.0
    while g >= 0.01:
        cur = np.interp(n - dly, n, cur, left=0.0, right=0.0)
        cur = np.tanh(drive * cur) / np.tanh(drive)
        cur = signal.sosfilt(lp, signal.sosfilt(hp, cur))
        out += g * cur
        g *= p["feedback"]
        if p["feedback"] <= 0.001:
            break
    sp = np.stack([out, np.roll(out, int(0.0007 * fs))], axis=1) * 0.7071       # slight width
    return sp


def _ir(fs, size_s, predelay_ms, damp_hz):
    from .vocal import _reverb_ir
    return _reverb_ir(fs, size_s, predelay_ms, damp_hz)


def _reverb(s, fs, p, total):
    ir = _ir(fs, p["size_s"], p["predelay_ms"], p["damp_hz"])
    out = np.zeros((total, 2))
    for c in range(2):
        y = signal.oaconvolve(s, ir[:, c])[:total]
        out[:len(y), c] = y
    return out


def _reverse_reverb(s, fs, p, n_pre):
    """Reverb of the reversed range, reversed back: swells up to the range start, then stops (30 ms fade)."""
    ir = _ir(fs, p["size_s"], 0.0, p["damp_hz"])[:max(1, n_pre)]
    out = np.zeros((n_pre + len(s), 2))
    for c in range(2):
        y = signal.oaconvolve(s[::-1], ir[:, c])[::-1]           # length len(s)+len(ir)-1, ends at the range end
        y = y[-(n_pre + len(s)):] if len(y) >= n_pre + len(s) else np.pad(y, (n_pre + len(s) - len(y), 0))
        out[:, c] = y
    f = min(int(0.03 * fs), len(s))
    out[n_pre + f:] = 0.0                                        # swell only: the dry word follows
    if f:
        out[n_pre:n_pre + f] *= (np.cos(np.linspace(0, np.pi / 2, f)) ** 2)[:, None]
    return out


# ---- insert effects: process the range, blend back with 10 ms crossfades (x outside the range untouched)
def _match(y, ref):
    ry, rr = np.sqrt(np.mean(y ** 2)), np.sqrt(np.mean(ref ** 2))
    return y if ry < 1e-9 or rr < 1e-9 else y * (rr / ry)


def _distortion(seg, fs, p):
    g = 1.0 + 30.0 * p["drive"] ** 1.5
    y = np.tanh(g * seg) / np.tanh(g)
    y = signal.sosfilt(signal.butter(2, min(p["tone_hz"], fs * 0.45), "lowpass", fs=fs, output="sos"), y, axis=0)
    return _match(y, seg)


def _lofi(seg, fs, p):
    hold = max(1, int(round(fs / p["rate_hz"])))
    idx = (np.arange(len(seg)) // hold) * hold
    y = seg[idx]
    q = 2 ** (int(round(p["bits"])) - 1)
    y = np.round(y * q) / q
    y = signal.sosfilt(signal.butter(4, min(p["rate_hz"] * 0.45, fs * 0.45), "lowpass", fs=fs, output="sos"), y, axis=0)
    return _match(y, seg)


def _wsola(z, fs, n_out, frame_s=0.040, search_s=0.012):
    """Time-stretch z (m, ch) to n_out samples, pitch kept: WSOLA (Hann frames, 50 % overlap, each frame taken
    where it best continues the previous one -> no phase cancellation on sung notes)."""
    m = len(z)
    g = int(frame_s * fs)
    hop = g // 2
    if m < 2 * g or n_out < 2 * g:
        idx = np.clip((np.arange(n_out) * (m / max(1, n_out))).astype(int), 0, m - 1)
        return z[idx]
    sr = int(search_s * fs)
    win = np.hanning(g)
    mono = z.mean(axis=1)
    out = np.zeros((n_out + g, z.shape[1]))
    norm = np.zeros(n_out + g)
    scale = m / n_out
    prev = 0
    for k, o in enumerate(range(0, n_out, hop)):
        c = int(o * scale)
        if k == 0:
            pos = 0
        else:
            nat = prev + hop                                 # natural continuation of the previous frame
            lo, hi = max(0, c - sr), min(m - g, c + sr)
            if hi <= lo or nat + g > m:
                pos = min(max(0, c), m - g)
            else:
                ref = mono[nat:nat + g]
                cand = mono[lo:hi + g]
                cc = signal.correlate(cand, ref, mode="valid", method="fft")
                pos = lo + int(np.argmax(cc))
        pos = min(max(0, pos), m - g)
        out[o:o + g] += z[pos:pos + g] * win[:, None]
        norm[o:o + g] += win
        prev = pos
    out = out[:n_out] / np.maximum(norm[:n_out], 1e-3)[:, None]
    return out


def _shift(seg, fs, ratio):
    """Pitch shift by `ratio`, same length: resample (pitch + length change) then WSOLA back to the length."""
    n = len(seg)
    if abs(ratio - 1) < 1e-4 or n < int(0.1 * fs):
        return seg.copy()
    pos = np.arange(0, n - 1, ratio)
    z = np.stack([np.interp(pos, np.arange(n), seg[:, c]) for c in range(seg.shape[1])], axis=1)
    if ratio > 1:                                            # pitch up: remove aliasing above the old Nyquist
        z = signal.sosfilt(signal.butter(6, fs * 0.45 / ratio, "lowpass", fs=fs, output="sos"), z, axis=0)
    return _wsola(z, fs, n)


def _pitch(seg, fs, p):
    return _match(_shift(seg, fs, 2 ** (p["semitones"] / 12)), seg)


def _doubler(seg, fs, p):
    """1–3 extra voices: slightly detuned (± cents), delayed 5–60 ms with slow drift, spread left / right."""
    n = len(seg)
    m = seg.mean(axis=1)
    out = seg.copy()
    nv = int(round(p["voices"]))
    ar = np.arange(n, dtype=np.float64)
    for v in range(nv):
        sign = 1 if v % 2 == 0 else -1
        cents = sign * p["detune_cents"] * (1 + 0.3 * v)
        r = 2 ** (cents / 1200)
        d = fs * p["delay_ms"] / 1000 * (1 + 0.35 * v)
        drift = 0.0006 * fs * np.sin(2 * np.pi * (0.23 + 0.11 * v) * ar / fs + v)
        det = _shift(m[:, None], fs, r)[:, 0]                # detune without drifting out of time (granular)
        y = np.interp(ar - d - drift, ar, det, left=0.0, right=0.0)
        pan = 0.5 + sign * 0.5 * p["width"]
        out[:, 0] += 0.7 * y * (1 - pan) * 2 ** 0.5 / (1 + 0.3 * v)
        out[:, 1 % seg.shape[1]] += 0.7 * y * pan * 2 ** 0.5 / (1 + 0.3 * v)
    return out


def _stutter(seg, fs, p):
    """Repeats the first slice of the range `repeats` times (gated, 3 ms fades), then the vocal continues."""
    sl = int(fs * p["slice_ms"] / 1000)
    out = seg.copy()
    if sl < int(0.01 * fs) or sl >= len(seg):
        return out
    piece = seg[:sl].copy()
    on = max(int(0.006 * fs), int(sl * p["gate"]))
    f = int(0.003 * fs)
    env = np.zeros(sl)
    env[:on] = 1.0
    if f and on > 2 * f:
        env[:f] = np.linspace(0, 1, f)
        env[on - f:on] = np.linspace(1, 0, f)
    piece = piece * env[:, None]
    reps = int(round(p["repeats"]))
    for k in range(reps):
        a = k * sl
        if a >= len(out):
            break
        m = min(sl, len(out) - a)
        out[a:a + m] = piece[:m]
    end = reps * sl                                    # soft return to the vocal after the last repeat
    if end < len(out) and f:
        out[end:end + f] *= np.linspace(0, 1, min(f, len(out) - end))[:, None]
    return out


def _telephone(seg, fs, p):
    lo, hi = p["low_hz"], min(p["high_hz"], fs * 0.45)
    if hi <= lo * 1.2:
        hi = lo * 1.2
    y = signal.sosfilt(signal.butter(4, [lo, hi], "bandpass", fs=fs, output="sos"), seg, axis=0)
    g = 1.0 + 8.0 * p["drive"]
    y = np.tanh(g * y / (np.abs(y).max() + 1e-9)) * (np.abs(y).max() + 1e-9) / np.tanh(g) if p["drive"] > 0 else y
    y = np.repeat(y.mean(axis=1, keepdims=True), seg.shape[1], axis=1)       # phone / radio = mono
    return _match(y, seg)


INSERT_FN = dict(distortion=_distortion, lofi=_lofi, pitch=_pitch, doubler=_doubler, stutter=_stutter,
                 telephone=_telephone)


def _insert(x, fs, op):
    n = len(x)
    i0, i1 = _range(op, fs, n)
    if i1 - i0 < int(0.02 * fs):
        return x
    p = op[4]
    seg = x[i0:i1].astype(np.float64)
    y = INSERT_FN[op[3]](seg, fs, p)
    w = np.full(i1 - i0, p["mix"])
    f = min(int(XFADE_S * fs), (i1 - i0) // 2)
    if f:
        r = np.sin(np.linspace(0, np.pi / 2, f)) ** 2
        if i0 > 0:
            w[:f] *= r
        if i1 < n:
            w[-f:] *= r[::-1]
    x[i0:i1] = (seg * (1 - w[:, None]) + y * w[:, None]).astype(np.float32)
    return x


def _level(fx, s):
    """Time effects keep the input's energy (echo: first repeat = input level by construction)."""
    rs = np.sqrt(np.mean(s ** 2)) if len(s) else 0.0
    rf = np.sqrt(np.mean(fx ** 2)) if len(fx) else 0.0
    return fx if rf < 1e-9 or rs < 1e-9 else fx * (rs / rf)


def render(x, fs, op):
    """x: processed (dry) vocal (n, ch) float32 -> (start index, effect signal (m, 2) float64)."""
    n = len(x)
    i0, i1 = _range(op, fs, n)
    if i1 - i0 < int(0.01 * fs) or op[3] not in TIME_KINDS:
        return i0, np.zeros((0, 2))
    p, k = op[4], op[3]
    s = _src(x, i0, i1, fs)
    st, en = extent(op, fs, n)
    if k == "echo":
        y = _echo(s, fs, p, en - st)
    elif k == "tape_echo":
        y = _tape(s, fs, p, en - st)
    elif k == "reverb":
        y = _level(_reverb(s, fs, p, en - st), s)
    else:
        y = _level(_reverse_reverb(s, fs, p, i0 - st), s)
        if i0 - st < int(min(MAX_TAIL_S, p["size_s"]) * fs):      # swell clipped at track start: fade it in
            f = min(int(0.02 * fs), len(y))
            y[:f] *= (np.sin(np.linspace(0, np.pi / 2, f)) ** 2)[:, None]
    f = min(int(END_FADE_S * fs), len(y) // 2)
    if f and k != "reverse_reverb":
        y[-f:] *= (np.cos(np.linspace(0, np.pi / 2, f)) ** 2)[:, None]
    return st, y * p["mix"]


def _pad(x, end):
    if end > len(x):
        x = np.concatenate([x, np.zeros((end - len(x), x.shape[1]), x.dtype)])
    return x


def apply(x, fs, op, wet=False):
    """Applies one fx op; returns the (possibly longer) array. wet=True: preset wet file (pad + optional duck)."""
    if not op[4].get("on", True):
        return x                                         # switched off: as if absent
    if op[3] in INSERT_KINDS:
        return x if wet else _insert(x, fs, op)            # preset wet left as is (no tail to double)
    n = len(x)
    st, en = extent(op, fs, n)
    i0, i1 = _range(op, fs, n)
    x = _pad(x, en)
    if wet:
        if op[4].get("preset_fx", "duck") == "duck" and i1 > i0:
            a, b = i0, min(len(x), i1 + int(DUCK_TAIL_S * fs))
            g = np.ones(len(x), np.float32)
            g[a:b] = 10 ** (DUCK_DB / 20)
            f = int(DUCK_FADE_S * fs)
            if f:
                lo = max(0, a - f)
                g[lo:a] = np.linspace(1, g[a], a - lo, dtype=np.float32)
                hi = min(len(x), b + f)
                g[b:hi] = np.linspace(g[a], 1, hi - b, dtype=np.float32)
            x = x * g[:, None]
        return x
    st, y = render(x[:n], fs, op)
    if len(y):
        if y.shape[1] != x.shape[1]:
            y = y[:, :x.shape[1]] if x.shape[1] < 2 else y
        x[st:st + len(y)] += y.astype(np.float32)
    return x
