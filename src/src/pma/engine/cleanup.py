"""Smart Vocal Cleanup + Smart Audio Repair (Vocals, 0.26).

Cleanup: finds the noise before the first phrase, after the last one and in long pauses between phrases and
returns regions to mute with gentle fades. Only pure-noise stretches are touched: phrases, breaths, word
endings and short (musical) pauses are kept; a recording whose pauses are already clean silence is left as is.
The result is one timeline edit op ("clean", head_end, tail_start, [[a, b], ...]) – undoable, the file stays.

Repair: finds isolated clicks, short clipped tops and dropouts. Safe cases are fixed in a COPY in the cache
(the original file is never written); risky ones (long clicks, crackle, long clipping, dropouts) are only
reported with their time so the user can listen. No noise reduction, no EQ – the voice keeps its character.
All analysis is 1-D per channel (no frame matrices) so long recordings stay light on memory."""
import hashlib
import os

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import median_filter

from . import smart as SM
from .common import atomic_write, load
from .. import log as L

VERSION = 1
CACHE = os.path.join(os.path.expanduser("~/.cache"), "linux-project-mastering-audio", "repair")

# ---------------------------------------------------------------- cleanup
HOP_S = 0.01            # 10 ms level frames
CONTENT_DB = 10.0       # frame this far above the noise floor = voice
BREATH_DB = 5.0         # … this far above, lasting >= BREATH_S = breath / soft ending (kept)
BREATH_S = 0.12
PRE_PAD = 0.25          # kept before a phrase (breath-in, soft consonants)
POST_PAD = 0.40         # kept after a phrase (word endings, decay)
GAP_MIN = 1.5           # shorter pauses are part of the performance – never touched
REGION_MIN = 0.5        # muting shorter stretches is pointless
NOISE_MAX_DB = -45.0    # a stretch louder than this is never “just noise” (quiet intro, ambience, talk)
CLEAN_FLOOR_DB = -65.0  # pauses already this quiet = intended / clean silence – left alone
HEAD_MIN = 0.3
FADE_OUT, FADE_IN = 0.15, 0.10
WET_TAIL = 1.5          # reverb/echo of the phrase is allowed to ring into a muted pause


def _mono_frames_db(x, fs):
    hop = max(1, int(HOP_S * fs))
    n = len(x) // hop
    if n == 0:
        return np.full(1, -120.0), hop
    sq = (x[:n * hop].astype(np.float32) ** 2).mean(axis=1) if x.ndim == 2 else x[:n * hop] ** 2
    rms = np.sqrt(sq.reshape(n, hop).mean(axis=1))
    return 20 * np.log10(rms + 1e-9), hop


def _runs(mask):
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1).tolist(), np.flatnonzero(d == -1).tolist()))


def analyze_cleanup(x, fs):
    """-> dict(head, tail, gaps, floor, dur, notes). Times in seconds of the track."""
    dur = len(x) / fs
    db, hop = _mono_frames_db(x, fs)
    fr = hop / fs
    res = dict(head=0.0, tail=dur, gaps=[], floor=-120.0, dur=dur, notes=[])
    if db.max() < -70:
        res["notes"].append("silent")
        return res
    floor = float(np.percentile(db, 10))
    res["floor"] = floor
    top = float(np.percentile(db, 95))
    if top - floor < 18:                           # voice hardly above the noise: cannot tell pauses safely
        res["notes"].append("low_contrast")
        return res
    content = db > floor + CONTENT_DB
    for s, e in _runs(db > floor + BREATH_DB):        # breaths and soft endings count as performance
        if (e - s) * fr >= BREATH_S:
            content[s:e] = True
    runs = _runs(content)
    if not runs:
        return res
    first, last = runs[0][0] * fr, runs[-1][1] * fr
    head = max(0.0, first - PRE_PAD)
    tail = min(dur, last + POST_PAD)
    lim = min(floor + BREATH_DB, NOISE_MAX_DB)

    def noise(a, b):                                # the whole stretch sits at the noise floor
        i, j = int(a / fr), int(b / fr)
        return j > i and float(np.percentile(db[i:j], 95)) < lim
    res["head"] = head if head >= HEAD_MIN and noise(0.0, head) else 0.0
    res["tail"] = tail if dur - tail >= HEAD_MIN and noise(tail, dur) else dur
    if floor < CLEAN_FLOOR_DB:
        res["notes"].append("clean_pauses")         # pauses are already silence – nothing to clean there
        return res
    for (_s0, e0), (s1, _e1) in zip(runs, runs[1:]):
        if (s1 - e0) * fr < GAP_MIN:
            continue
        a, b = e0 * fr + POST_PAD, s1 * fr - PRE_PAD
        if b - a >= REGION_MIN and noise(a, b):
            res["gaps"].append([round(a, 3), round(b, 3)])
    return res


def clean_op(res):
    """Timeline op for analyze_cleanup's result, or None when there is nothing to do."""
    if res["head"] <= 0 and res["tail"] >= res["dur"] and not res["gaps"]:
        return None
    return ["clean", round(res["head"], 3), round(res["tail"], 3), res["gaps"]]


def _minus(i, j, protect):
    """[i, j) without the protected sample ranges (1.2.0: effect tails / swells are never muted as noise)."""
    parts = [(i, j)]
    for pa, pb in protect:
        nxt = []
        for a, b in parts:
            if pb <= a or pa >= b:
                nxt.append((a, b))
                continue
            if pa > a:
                nxt.append((a, pa))
            if pb < b:
                nxt.append((pb, b))
        parts = nxt
    return parts


def apply_clean(x, fs, op, wet=False, protect=()):
    """In place on a (n, ch) array: mutes the op's regions with fades placed inside the noise.
    protect: sample ranges [(a, b)] left untouched (written by an earlier effect op)."""
    head, tail, gaps = float(op[1]), float(op[2]), op[3]
    regions = ([[0.0, head]] if head > 0 else []) + [list(g) for g in gaps] + [[tail, 1e9]]
    n = len(x)
    spans = []
    for a, b in regions:
        if wet and a > 0:
            a += WET_TAIL
        i0, j0 = max(0, int(a * fs)), min(n, int(b * fs))
        spans += _minus(i0, j0, protect) if protect else [(i0, j0)]
    for i, j in spans:
        if j - i < int(0.05 * fs):
            continue
        fo = 0 if i == 0 else min(int(FADE_OUT * fs), (j - i) // 2)
        fi = 0 if j >= n else min(int(FADE_IN * fs), (j - i) // 2)
        if fo:
            x[i:i + fo] *= np.cos(np.linspace(0, np.pi / 2, fo, dtype=np.float32))[:, None] ** 2
        if fi:
            x[j - fi:j] *= np.sin(np.linspace(0, np.pi / 2, fi, dtype=np.float32))[:, None] ** 2
        x[i + fo:j - fi] = 0
    return x


def cleanup_path(path):
    """Process-pool job: analysis of the (raw or repaired) vocal file -> (op or None, result dict)."""
    x, fs = load(path)
    res = analyze_cleanup(x, fs)
    op = clean_op(res)
    L.log(f"{os.path.basename(path)}: cleanup – head {res['head']:.2f} s, tail from {res['tail']:.2f} s, "
          f"{len(res['gaps'])} pauses, floor {res['floor']:.0f} dBFS {res['notes']}", tag="smart")
    return op, res


# ---------------------------------------------------------------- repair
BLOCK = 256
CLICK_K = 25.0          # second-difference spike vs the local typical level
CLICK_FIX_S = 0.0015    # up to this long: fixed automatically
CLICK_MAX_S = 0.004     # up to this long: still a click, but only reported (longer = consonant / transient)
ISOLATION = 6.0         # spike vs the largest second difference within 2 ms around it
CRACKLE_N = 8           # this many clicks within ±1 s = crackle / distortion – reported, not fixed
DROP_S = 0.002


def _events(mask, join):
    idx = np.flatnonzero(mask)
    if not len(idx):
        return []
    cut = np.flatnonzero(np.diff(idx) > join)
    starts = np.r_[idx[0], idx[cut + 1]]
    ends = np.r_[idx[cut], idx[-1]] + 1
    return list(zip(starts.tolist(), ends.tolist()))


def _find_clicks(col, fs):
    d2 = np.zeros_like(col)
    d2[1:-1] = col[:-2] - 2 * col[1:-1] + col[2:]
    a = np.abs(d2)
    nb = len(a) // BLOCK
    if nb < 3:
        return []
    blk = np.median(a[:nb * BLOCK].reshape(nb, BLOCK), axis=1)
    loc = median_filter(blk, size=17, mode="nearest")
    scale = np.repeat(np.maximum(loc, 1e-5).astype(np.float32), BLOCK)
    scale = np.r_[scale, np.full(len(a) - len(scale), scale[-1])]
    ev = _events(a > CLICK_K * scale, int(0.0005 * fs))
    w = int(0.002 * fs)
    out = []
    for s, e in ev:                                  # a click is a lone spike: quiet just around it
        pk = a[s:e].max()
        around = np.r_[a[max(0, s - w):max(0, s - 1)], a[e + 1:e + w]]
        if len(around) and pk > ISOLATION * around.max():
            out.append((s, e))
    return out


def _flat_runs(x, fs):
    """Levels of digital clipping: >= 3 equal samples at |x| > 0.1 (several times in the file)."""
    lv = []
    for c in range(x.shape[1]):
        col = x[:, c]
        eq = (np.abs(np.diff(col)) < 1e-7) & (np.abs(col[1:]) > 0.1)
        for s, e in _runs(eq):
            if e - s >= 2:
                lv.append(float(abs(col[s + 1])))
    if not lv:
        return []
    v, n = np.unique(np.round(lv, 4), return_counts=True)
    return v[n >= 3].tolist()


def _fix_span(col, s, e, fs):
    """Cubic re-draw of col[s:e] from the samples around. False when the result would not be safe."""
    k = max(8, e - s)
    lo, hi = max(0, s - k), min(len(col), e + k)
    if s - lo < 4 or hi - e < 4:
        return False
    xs = np.r_[np.arange(lo, s), np.arange(e, hi)]
    y = CubicSpline(xs, col[xs])(np.arange(s, e)).astype(np.float32)
    ref = float(np.abs(col[xs]).max())
    if float(np.abs(y).max()) > ref * 1.2 + 1e-4:      # would invent a bigger peak – leave it
        return False
    col[s:e] = y
    return True


def repair_audio(x, fs):
    """-> (repaired copy, report). report: list of dict(t, kind, fixed); kinds click, crackle, clip, clip_long, dropout."""
    x = np.array(x, dtype=np.float32, copy=True)
    rep, busy = [], []                  # busy: long clipped runs – their corners are not clicks
    peak = float(np.abs(x).max()) if len(x) else 0.0
    if peak < 1e-4:
        return x, rep
    # clipped tops: flat runs (digital clipping at any level) or runs at the file's own peak
    flat = _flat_runs(x, fs)
    thr = peak * 0.995
    n_flat = sum(len(SM.flat_runs(x[:, c], thr)) for c in range(x.shape[1])) if peak > 0.3 else 0
    if flat or n_flat >= 3:                            # real digital clipping repeats; 1–2 equal tops = chance
        before = x.copy()
        lvl = min(list(flat) + ([thr] if n_flat >= 3 else []))
        # one pass, only flat (real) clips; a confirmed clip level (identical samples, repeated) -> 3 samples enough
        _d, long_runs = SM.redraw_clips(x, fs, lvl * 0.9999, flat_only=True, min_len=3 if flat else 4)
        ch = np.any(before != x, axis=1)
        for s, e in _events(ch, int(0.05 * fs)):
            heavy = np.count_nonzero(ch[s:e]) > 0.15 * max(e - s, int(0.02 * fs))
            if heavy:                                  # cannot be restored safely -> leave the original untouched
                x[s:e] = before[s:e]
            rep.append(dict(t=s / fs, kind="clip_long" if heavy else "clip", fixed=not heavy))
            busy.append((s, e))
        del before
        for _c, s, e in long_runs:
            rep.append(dict(t=s / fs, kind="clip_long", fixed=False))
            busy.append((s, e))
    # dropouts: digital zeros inside sound
    z = np.all(np.abs(x) < 1e-7, axis=1)
    lvl = np.abs(x).max(axis=1)
    w = int(0.005 * fs)
    for s, e in _runs(z):
        if e - s < DROP_S * fs or s < w or e + w > len(x):
            continue
        if lvl[s - w:s].max() > 0.01 and lvl[e:e + w].max() > 0.01:
            rep.append(dict(t=s / fs, kind="dropout", fixed=False))
            busy.append((s, e))
    # clicks
    pad = 2
    for c in range(x.shape[1]):
        col = x[:, c]
        ev = _find_clicks(col, fs)
        g = int(0.005 * fs)
        ev = [(s, e) for s, e in ev if (e - s) <= CLICK_MAX_S * fs
              and not any(bs - g <= s <= be + g for bs, be in busy)]
        if not ev:
            continue
        starts = np.array([s for s, _ in ev])
        for s, e in ev:
            t = s / fs
            dense = np.count_nonzero(np.abs(starts - s) < fs) >= CRACKLE_N
            if dense:
                rep.append(dict(t=t, kind="crackle", fixed=False))
            elif (e - s) <= CLICK_FIX_S * fs and _fix_span(col, max(0, s - pad), min(len(col), e + pad), fs):
                rep.append(dict(t=t, kind="click", fixed=True))
            else:
                rep.append(dict(t=t, kind="click", fixed=False))
    return x, _merge(rep)


def _merge(rep, win=0.5):
    """One entry per kind and moment (stereo / neighbouring events reported once); crackle -> one per second."""
    out = []
    for r in sorted(rep, key=lambda r: (r["kind"], r["t"])):
        o = out[-1] if out else None
        span = 1.0 if r["kind"] == "crackle" else win
        if o and o["kind"] == r["kind"] and o["fixed"] == r["fixed"] and r["t"] - o["last"] < span:
            o["n"] += 1
            o["last"] = r["t"]
            continue
        out.append(dict(r, n=1, last=r["t"]))
    for o in out:
        o.pop("last")
    return sorted(out, key=lambda r: r["t"])


def repair_path(path):
    """Process-pool job: -> (repaired copy path or None when nothing was fixed, report).
    The copy keeps the original's sample rate and is cached by file + mtime."""
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|r{VERSION}".encode()).hexdigest()[:16]
    stem = os.path.splitext(os.path.basename(path))[0]
    d = os.path.join(CACHE, key)
    out = os.path.join(d, f"{stem}.wav")
    rp = os.path.join(d, "report.json")
    if os.path.exists(rp):                            # 1.2.0: already repaired -> no new decode / repair on open
        import json
        try:
            with open(rp) as f:
                c = json.load(f)
            if c.get("out") is None or os.path.exists(out):
                os.utime(d)
                return (out if c.get("out") else None), c["rep"]
        except (OSError, ValueError, KeyError):
            pass
    x, fs = load(path)
    y, rep = repair_audio(x, fs)
    fixed = sum(r["n"] for r in rep if r["fixed"])
    L.log(f"{os.path.basename(path)}: repair – {fixed} fixed, {sum(r['n'] for r in rep if not r['fixed'])} "
          f"to check", tag="smart")
    os.makedirs(d, exist_ok=True)
    if fixed and not os.path.exists(out):
        atomic_write(out, y, fs, "FLOAT")
    _save_rep(rp, out if fixed else None, rep)
    return (out if fixed else None), rep


def _save_rep(rp, out, rep):
    import json
    try:
        tmp = rp + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"out": out, "rep": rep}, f, default=lambda o: o.item() if hasattr(o, "item") else str(o))
        os.replace(tmp, rp)
    except (OSError, TypeError, ValueError):
        pass


def analyze_track(path):
    """Process-pool job for "Analyze all vocals": Repair + Cleanup analysis of one original file, nothing applied.
    -> (repaired copy or None, repair report, clean op or None, cleanup result)."""
    out, rep = repair_path(path)
    op, res = cleanup_path(out or path)
    return out, rep, op, res
