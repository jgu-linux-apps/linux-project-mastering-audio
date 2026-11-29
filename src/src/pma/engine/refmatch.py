"""Smart Reference Matching (0.27) – analysis part.

profile(path) measures a song (the reference or the user's material) once, with one decode, in blocks:
  - album_smart.analyze_signal: tonal zones (whole song + 8 s sections), LUFS, LRA, true peak, PLR, duration
  - crest (true peak - P95 short-term = PLR), density (spread of short-term loudness)
  - stereo: side/mid energy ratio in low / mid / high, mean L/R correlation of loud blocks
  - transient strength: P95 of the 10 ms energy rise (how sharp the attacks are)
  - confidence: how much a measurement can be trusted (duration, loud sections, zone stability)
The result is a small JSON-safe dict, cached by (path, mtime, size, VERSION). The reference file is only read.
"""
import hashlib
import json
import os

import numpy as np

from . import album_smart as AS
from . import analysis as A
from . import master as M
from .common import CACHE_ROOT, atomic_json, touch
from .. import log as L

VERSION = 2
MB_PER_SECOND = 4.5    # peak memory of one match job per second of audio (measured: 6:03 song ≈ 1.5 GB)
MATCH_VERSION = 4      # bump when the matching rules change (invalidates cached results)
CACHE = os.path.join(CACHE_ROOT, "refmatch")
WIDTH_BANDS = {"low": (0, 120), "mid": (120, 4000), "high": (4000, 1e9)}
_BLOCK = 1 << 18                     # samples per block for stereo / transient stats (O(1) memory)


def _key(path):
    st = os.stat(path)
    h = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_mtime_ns}|{st.st_size}|{VERSION}".encode()).hexdigest()
    return os.path.join(CACHE, h[:20] + ".json")


def _stereo(x, fs):
    """Side/mid energy per band and loud-block L/R correlation; mono -> width 0, corr 1."""
    if x.ndim == 1 or x.shape[1] < 2:
        return {k: 0.0 for k in WIDTH_BANDS}, 1.0, True
    sd = me = 0.0                                  # dual mono (also after lossy coding): side < -30 dB of mid (AAC leaves ~-36 dB)
    for s in range(0, len(x), _BLOCK):
        seg = np.asarray(x[s:s + _BLOCK], dtype=np.float64)
        sd += float(((seg[:, 0] - seg[:, 1]) ** 2).sum())
        me += float(((seg[:, 0] + seg[:, 1]) ** 2).sum())
    if sd <= me * 1e-3:
        return {k: 0.0 for k in WIDTH_BANDS}, 1.0, True
    n = 4096
    freqs = np.fft.rfftfreq(n, 1 / fs)
    sel = {k: (freqs >= lo) & (freqs < hi) for k, (lo, hi) in WIDTH_BANDS.items()}
    em = {k: 0.0 for k in WIDTH_BANDS}
    es = {k: 0.0 for k in WIDTH_BANDS}
    cw, cs = 0.0, 0.0
    blk = int(0.4 * fs)
    for s in range(0, len(x) - n, _BLOCK):
        seg = np.asarray(x[s:s + _BLOCK + n], dtype=np.float32)
        m, d = (seg[:, 0] + seg[:, 1]) * 0.5, (seg[:, 0] - seg[:, 1]) * 0.5
        frames = (len(seg) - n) // n
        if frames > 0:
            win = np.hanning(n).astype(np.float32)
            pm = np.abs(np.fft.rfft(m[:frames * n].reshape(frames, n) * win, axis=1)) ** 2
            ps = np.abs(np.fft.rfft(d[:frames * n].reshape(frames, n) * win, axis=1)) ** 2
            for k, b in sel.items():
                em[k] += float(pm[:, b].sum())
                es[k] += float(ps[:, b].sum())
        nb = len(seg) // blk
        if nb:
            l, r = seg[:nb * blk, 0].reshape(nb, blk), seg[:nb * blk, 1].reshape(nb, blk)
            l = l - l.mean(axis=1, keepdims=True)
            r = r - r.mean(axis=1, keepdims=True)
            e = (l * l).sum(axis=1) * (r * r).sum(axis=1)
            c = (l * r).sum(axis=1) / np.sqrt(e + 1e-20)
            w = np.sqrt(e)
            loud = w > (w.max() * 1e-3 if w.size else 0)
            cw += float((c[loud] * w[loud]).sum())
            cs += float(w[loud].sum())
    width = {k: float(es[k] / (em[k] + 1e-20)) for k in WIDTH_BANDS}
    return width, (cw / cs if cs else 1.0), False


def _transients(x, fs):
    """P95 of positive 10 ms energy rises in dB over loud parts (higher = sharper attacks)."""
    hop = max(1, int(0.01 * fs))
    rises = []
    for s in range(0, len(x), _BLOCK):
        seg = np.asarray(x[s:s + _BLOCK], dtype=np.float32)
        m = seg.mean(axis=1) if seg.ndim == 2 else seg
        nb = len(m) // hop
        if nb < 3:
            continue
        e = 10 * np.log10((m[:nb * hop].reshape(nb, hop) ** 2).mean(axis=1) + 1e-12)
        d = np.diff(e)
        keep = e[1:] > -45
        rises.append(d[keep & (d > 0)])
    r = np.concatenate(rises) if rises else np.zeros(0)
    return float(np.percentile(r, 95)) if r.size > 20 else 0.0


def _confidence(a):
    """0..1: short songs, few loud 8 s sections or a tone that jumps between sections lower the trust."""
    dur = min(1.0, a["seconds"] / 60.0)
    segs = a["segments"]
    nseg = min(1.0, len(segs) / 6.0)
    if len(segs) >= 2:
        std = float(np.mean([np.std([s[k] for s in segs]) for k in AS.ZONE_KEYS]))
        stab = float(np.clip(1.0 - (std - 1.0) / 4.0, 0.2, 1.0))
    else:
        stab = 0.4
    return round(float(0.3 * dur + 0.3 * nseg + 0.4 * stab), 3)


def profile_signal(x, fs, path):
    from . import dsp
    a = AS.analyze_signal(x, fs, path, keep_spectrum=True)
    st = dsp.short_term(x, fs, 0.5)
    st = st[st > -60]
    width, corr, mono = _stereo(x, fs)
    a.update(fs=int(fs), channels=1 if mono else 2, crest=a["plr"], width=width, corr=float(corr), mono=mono,
             density=float(np.percentile(st, 95) - np.percentile(st, 10)) if st.size > 4 else 0.0,
             st_lufs=[round(float(np.percentile(st, q)), 2) for q in (10, 50, 95)] if st.size > 4 else None,
             transient=_transients(x, fs), version=VERSION)
    segs = a["segments"]
    a["variability"] = ({k: round(float(np.std([g[k] for g in segs])), 2) for k in AS.ZONE_KEYS}
                        if len(segs) >= 2 else None)    # how much the tone changes between 8 s sections
    lv = np.array([v for _t, v in a["seg_info"]])
    if lv.size >= 3:                                    # loud sections (chorus-like) vs quieter ones (verse-like)
        thr = np.percentile(lv, 60)
        a["sec_loud"] = AS._zones_mean([g for g, v in zip(segs, lv) if v >= thr])
        a["sec_quiet"] = AS._zones_mean([g for g, v in zip(segs, lv) if v < thr]) if (lv < thr).sum() >= 2 else None
    else:
        a["sec_loud"] = a["sec_quiet"] = None
    a["confidence"] = _confidence(a)
    return json.loads(json.dumps(a))        # same types as a cached profile (tuples -> lists), JSON-safe


def profile(path, use_cache=True):
    """Pool job (module level). The file is opened read-only and never written."""
    cp = _key(path)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp) as f:
                a = json.load(f)
            if a.get("version") == VERSION:
                touch(cp)
                return a
        except (OSError, ValueError):
            pass
    x, fs = A._load_any(path)
    a = profile_signal(x, fs, path)
    try:
        os.makedirs(CACHE, exist_ok=True)
        atomic_json(cp, a)
    except OSError:
        pass
    L.log(f"{os.path.basename(path)}: profil – {fs} Hz, {a['lufs']:.1f} LUFS, crest {a['crest']:.1f}, "
          f"corr {a['corr']:.2f}, szer. {a['width']['mid']:.2f}, pewność {a['confidence']:.2f}", tag="ref")
    return a


# ------------------------------------------------------------------ Comparison + Matching plan (no audio change)
# Character locks: a correction is never made in the direction that would remove the chosen character.
# (zone, direction) – direction +1 = "do not boost", -1 = "do not cut".
LOCKS = {
    "warm": [("sub", -1), ("bass", -1), ("lowmid", -1), ("air", +1), ("presence", +1)],
    "lofi": [("air", +1), ("presence", +1), ("sub", +1), ("lowmid", -1)],
    "vintage": [("air", +1), ("lowmid", -1)],
    "rap": [("sub", -1), ("bass", -1), ("presence", -1)],
    "punch": [("bass", -1), ("presence", -1)],
}
NEED = 2.0               # dB – a tonal difference smaller than this is the song's own colour, not a problem
FRACTION = 0.5           # at most half of a (trusted, persistent) difference is corrected
LOUD_NOTE = 1.0          # LU – only reported, never chased automatically
WIDTH_LOW, WIDTH_HIGH = 0.6, 1.6     # side/mid ratio vs the reference outside this range is worth a note
WIDTH_MAX_DB = 1.5


def _sig(value, need):
    """Significance of a difference against the threshold that still counts as the song's own colour."""
    v = abs(value)
    return "none" if v < 0.5 * need else "minor" if v < need else "notable" if v < 2 * need else "major"


def _rel(z):
    off = float(np.median(list(z.values())))
    return {k: v - off for k, v in z.items()}


def compare(src, ref):
    """Structured comparison. Measurements of both files stay separate (src / ref); every difference is
    level-independent (tone is tilt-normalised, dynamics are ratios of the file's own levels), i.e. loudness
    matched – a louder file is never read as 'better'. Returns also what could not be compared reliably."""
    conf = round(min(src["confidence"], ref["confidence"]), 3)
    need = NEED + 2.0 * (1.0 - conf)
    devs = {k: round(v, 2) for k, v in _rel({k: src["zones"][k] - ref["zones"][k] for k in AS.ZONE_KEYS}).items()}
    persist = {k: round(float(AS._persist(src, k, d)), 2) if abs(d) >= 0.5 else 1.0 for k, d in devs.items()}
    w = {k: (src["width"][k] + 1e-6) / (ref["width"][k] + 1e-6) for k in WIDTH_BANDS}
    diffs, unc = [], []
    for k, d in devs.items():
        sg = _sig(d, need)
        if sg in ("notable", "major") and persist[k] < AS.PERSIST:
            sg = "minor"                                 # not steady across the song -> not a firm conclusion
        diffs.append(dict(key=k, group="tone", value=d, unit="dB", sig=sg, persist=persist[k]))
    # same kind of sections compared with each other (loud with loud), never random fragments
    sections = None
    if src.get("sec_loud") and ref.get("sec_loud"):
        sl = _rel({k: src["sec_loud"][k] - ref["sec_loud"][k] for k in AS.ZONE_KEYS})
        sections = dict(loud={k: round(v, 2) for k, v in sl.items()})
        if src.get("sec_quiet") and ref.get("sec_quiet"):
            sq = _rel({k: src["sec_quiet"][k] - ref["sec_quiet"][k] for k in AS.ZONE_KEYS})
            sections["quiet"] = {k: round(v, 2) for k, v in sq.items()}
        else:
            unc.append("quiet_sections")
    else:
        unc.append("sections")
    for key, v, thr, unit in (("crest", src["crest"] - ref["crest"], 3.0, "dB"), ("lra", src["lra"] - ref["lra"], 3.0, "LU"),
                              ("density", src["density"] - ref["density"], 3.0, "LU"),
                              ("transient", src["transient"] - ref["transient"], 2.0, "dB")):
        diffs.append(dict(key=key, group="dynamics", value=round(float(v), 2), unit=unit, sig=_sig(v, thr * (1.5 - 0.5 * conf))))
    if src["mono"] or ref["mono"]:
        unc.append("stereo_mono")
    else:
        for k, r_ in w.items():
            if ref["width"][k] < 0.01 and src["width"][k] < 0.01:
                continue
            db_ = 10 * np.log10(r_)
            diffs.append(dict(key="width_" + k, group="stereo", value=round(float(r_), 2), unit="×", sig=_sig(db_, 3.0)))
        diffs.append(dict(key="corr", group="stereo", value=round(src["corr"] - ref["corr"], 2), unit="",
                          sig=_sig(src["corr"] - ref["corr"], 0.2)))
        if src["corr"] < 0.3:
            unc.append("phase")
    for who, a in (("src", src), ("ref", ref)):
        if a["seconds"] < 15:
            unc.append("short_" + who)
        if a["confidence"] < 0.5:
            unc.append("lowconf_" + who)
    loud = dict(src_lufs=src["lufs"], ref_lufs=ref["lufs"], offset=round(src["lufs"] - ref["lufs"], 2),
                src_tp=src["tp"], ref_tp=ref["tp"], note="level only – all other differences are loudness matched")
    return dict(conf=conf, need=round(need, 1), zones=devs, persist=persist, diffs=diffs, sections=sections,
                loudness=loud, uncomparable=unc, lufs=loud["offset"], crest=src["crest"] - ref["crest"],
                lra=src["lra"] - ref["lra"], width=w, corr=src["corr"], ref_corr=ref["corr"],
                mono=src["mono"] or ref["mono"], transient=src["transient"] - ref["transient"])


ZONE_F = {k: f for k, _lo, _hi, f in AS.ZONES}
MAX_ITER = 3             # plan -> render -> re-analyze, at most 3 rounds, then stop
GLUE_CHARS = ("punch",)
GLUE_MAX = 2.0           # gentle glue only (1.2–2:1, slow attack)  # characters whose dynamics are part of the sound – never glued by the matcher


def plan(src, ref, character=None, cmp_=None):
    """Individual plan from the measurements (never a copy of the reference curve).
    Returns eq [(type, f0, gain, q)], glue (thr, ratio) | None, width (dB) and notes [(kind, key, value, why)]:
    kind 'eq' | 'glue' | 'width' = will be done; 'keep' = deliberately not done (why); 'info'."""
    c = cmp_ or compare(src, ref)
    conf, need = c["conf"], c["need"]
    locks = dict(LOCKS.get(character or "", []))
    keys = AS.ZONE_KEYS
    main_k = max(keys, key=lambda k: abs(c["zones"][k]))
    eq, notes = [], []
    if conf < 0.35:
        notes.append(("keep", "all", conf, "lowconf"))
        return dict(eq=[], glue=None, width=0.0, notes=notes, conf=conf, need=need, cmp=c, character=character)
    for i, k in enumerate(keys):
        typ, f0, q, gmax = ZONE_F[k]
        dev = c["zones"][k]
        if abs(dev) < need:
            if abs(dev) >= 1.0:
                notes.append(("keep", k, dev, "small"))
            continue
        near_main = k != main_k and abs(keys.index(main_k) - i) == 1
        if near_main and abs(dev) < 0.5 * abs(c["zones"][main_k]) and np.sign(dev) == np.sign(c["zones"][main_k]):
            notes.append(("keep", k, dev, "side"))   # spill-over of the larger neighbouring difference
            continue
        if c["persist"][k] < AS.PERSIST:
            notes.append(("keep", k, dev, "unsteady"))
            continue
        g = -FRACTION * dev * min(1.0, 0.5 + conf) * min(1.0, c["persist"][k] / 0.8)
        g = float(np.clip(g, -gmax, gmax))          # gmax <= 2.5 dB: a ceiling, never a target
        if k in locks and np.sign(g) == locks[k]:
            notes.append(("keep", k, dev, "character"))
            continue
        if abs(g) < 0.5:
            notes.append(("keep", k, dev, "small"))
            continue
        eq.append((typ, f0, round(g, 1), q))
        notes.append(("eq", k, round(g, 1), round(dev, 1)))
    glue = None
    dense = src["density"] - ref["density"]
    # the material itself must be uneven – a less dynamic reference alone is never a reason to compress
    uneven = (c["crest"] > 3.0 and (c["lra"] > 2.0 or dense > 2.0)) or (src["lra"] > 10.0 and c["lra"] > 1.5) \
        or (src["lra"] > 6.0 and c["lra"] > 4.0)
    if uneven and conf >= 0.5 and character not in GLUE_CHARS:
        ratio = 1.2 + 0.08 * max(0.0, c["crest"] - 3.0) + 0.05 * max(0.0, c["lra"] - 2.0)
        ratio = round(float(np.clip(ratio, 1.2, GLUE_MAX)), 2)
        glue = (-20.0, ratio)                        # slow attack: the natural transients stay
        notes.append(("glue", "crest", ratio, round(c["crest"], 1)))
    elif c["crest"] > 3.0:
        notes.append(("keep", "crest", round(c["crest"], 1), "dyn_choice"))
    elif c["crest"] < -3.0:
        notes.append(("keep", "crest", round(c["crest"], 1), "unrecoverable"))
    width = 0.0
    if src["mono"]:
        if not ref["mono"]:
            notes.append(("keep", "width", 0, "mono"))
    elif not ref["mono"]:
        wr = c["width"]["mid"]
        if src["corr"] < 0.5:
            notes.append(("keep", "width", round(src["corr"], 2), "phase"))
        elif wr < WIDTH_LOW and conf >= 0.6 and character not in ("lofi", "vintage"):
            width = round(float(min(WIDTH_MAX_DB, 0.5 * 10 * np.log10(1 / wr))), 1)
            notes.append(("width", "mid", width, round(wr, 2)))
        elif wr > WIDTH_HIGH:
            notes.append(("keep", "width", round(wr, 2), "wider_ok"))
    if abs(c["lufs"]) >= LOUD_NOTE:
        notes.append(("info", "lufs", round(c["lufs"], 1), None))
    return dict(eq=eq, glue=glue, width=width, notes=notes, conf=conf, need=need, cmp=c, character=character)


def chain_for(master_key, a=None, ref=None):
    """The mastering chain the song will get anyway (the preset keeps the direction). 'smart' -> the song's own
    Smart Album chain towards the reference, 'off' -> None."""
    if master_key == "smart" and a is not None:
        tgt = AS.album_target([a], dict(spectrum=ref["spectrum"]) if ref else None)
        return AS.plan_track(a, tgt, AS.BASE, n_tracks=1)[0]
    return master_key if master_key in M.PRESETS else None


def _heard(x, fs, recipe, chain, path):
    """What the export will sound like before normalization: match recipe -> mastering chain, profiled."""
    from . import doctor as D
    y = D.apply_fixes(x, fs, recipe, os.path.basename(path)) if recipe else x
    if chain is not None:
        y, _gr = M.process(y, fs, chain, os.path.basename(path))
    return profile_signal(y, fs, path)


def _recipe(eq, glue, width):
    r = {}
    if eq:
        r["eq"] = [list(e) for e in eq]
    if glue:
        r["glue"] = list(glue)
    if width:
        r["width"] = width
    return r


def _sig_count(c):
    return sum(1 for d in c["diffs"] if d["group"] == "tone" and d["sig"] in ("notable", "major"))


def _match_key(path, ref, master_key, character, base_recipe):
    """Same song file + same reference file + same settings -> same result (nothing is recomputed).
    Any change of the song, the reference, the mastering style, the character or the Doctor recipe invalidates it."""
    st = os.stat(path)
    rp = ref.get("path", "")
    rs = os.stat(rp) if rp and os.path.exists(rp) else None
    ident = [os.path.abspath(path), st.st_mtime_ns, st.st_size, rp, rs and rs.st_mtime_ns, rs and rs.st_size,
             round(ref["lufs"], 3), ref.get("version"), master_key, character,
             json.dumps(base_recipe or {}, sort_keys=True), VERSION, MATCH_VERSION]
    return os.path.join(CACHE, "match_" + hashlib.sha1(repr(ident).encode()).hexdigest()[:20] + ".json")


def match_path(path, ref, master_key="gentle", character=None, base_recipe=None, use_cache=True):
    """Cached wrapper of _match (pool job)."""
    cp = _match_key(path, ref, master_key, character, base_recipe)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp) as f:
                r = json.load(f)
            touch(cp)
            r["cached"] = True
            return r
        except (OSError, ValueError):
            pass
    r = _match(path, ref, master_key, character, base_recipe)
    try:
        os.makedirs(CACHE, exist_ok=True)
        atomic_json(cp, r)
    except (OSError, TypeError, ValueError):
        pass
    return r


def _match(path, ref, master_key="gentle", character=None, base_recipe=None):
    """Pool job. path = the original; base_recipe = existing Doctor recipe (kept, our EQ is appended).
    Plan -> render in memory -> re-analyze -> correct the plan (halve / drop what did not help) -> at most MAX_ITER.
    Nothing is written; the UI renders the accepted recipe into the cache with doctor.fix_path (original untouched)."""
    from . import doctor as D
    x, fs = A._load_any(path)
    base = dict(base_recipe or {})
    xb = D.apply_fixes(x, fs, base, os.path.basename(path)) if base else x
    a0 = profile_signal(xb, fs, path)                 # the material itself (for the chain of 'smart')
    chain = chain_for(master_key, a0, ref)
    before = _heard(xb, fs, None, chain, path)
    c0 = compare(before, ref)
    p = plan(before, ref, character, c0)
    eq, glue, width = list(p["eq"]), p["glue"], p["width"]
    log, after, c1 = [], before, c0
    for it in range(1, MAX_ITER + 1):
        rec = _recipe(eq, glue, width)
        if not rec:
            break
        after = _heard(xb, fs, rec, chain, path)
        c1 = compare(after, ref)
        changed = []
        new_eq = []
        for typ, f0, g, q in eq:
            k = next(z for z in AS.ZONE_KEYS if ZONE_F[z][1] == f0 and ZONE_F[z][0] == typ)
            d0, d1 = c0["zones"][k], c1["zones"][k]
            if abs(d1) > abs(d0) - 0.2 or np.sign(d1) != np.sign(d0) and abs(d1) > 0.5 * p["need"]:
                g2 = round(g / 2, 1)                  # did not help or overshot -> halve, then drop
                changed.append((k, g, g2 if abs(g2) >= 0.5 else 0.0))
                if abs(g2) >= 0.5:
                    new_eq.append((typ, f0, g2, q))
            else:
                new_eq.append((typ, f0, g, q))
        allowed = min(3.0, max(1.0, 0.5 * c0["crest"]))  # at most half of the excess dynamics may go
        if glue and (before["crest"] - after["crest"] > allowed or after["transient"] < before["transient"] - 1.5):
            if glue[1] > 1.3:                          # too much: soften first, drop only if already gentle
                r2 = round(1.2 + (glue[1] - 1.2) / 2, 2)
                changed.append(("glue", glue[1], r2))
                glue = (glue[0], r2)
            else:
                changed.append(("glue", glue[1], 0.0))  # flattened the dynamics / dulled the attacks
                glue = None
        if width and (after["corr"] < before["corr"] - 0.1 or after["corr"] < 0.3):
            changed.append(("width", width, 0.0))   # hurt mono compatibility
            width = 0.0
        tp_note = [("tp", round(after["tp"] - before["tp"], 1), None)] if after["tp"] > before["tp"] + 1.0 else []
        log.append(dict(iter=it, distance=round(distance(c1), 2), sig=_sig_count(c1), changes=changed + tp_note))
        eq = new_eq
        if not changed:
            break
    rec = _recipe(eq, glue, width)
    if rec and log and any(ch[0] != "tp" for ch in log[-1]["changes"]):            # last round still changed something -> measure the final plan
        after = _heard(xb, fs, rec, chain, path)
        c1 = compare(after, ref)
    zs = [next(z for z in AS.ZONE_KEYS if ZONE_F[z][1] == e[1]) for e in eq]
    gain = sum(abs(c0["zones"][z]) - abs(c1["zones"][z]) for z in zs)        # the zones we touched got closer
    worse = [z for z in AS.ZONE_KEYS if z not in zs and abs(c1["zones"][z]) > max(abs(c0["zones"][z]) + 0.5,
                                                                              0.5 * p["need"])]
    improved = rec and not worse and _sig_count(c1) <= _sig_count(c0) and \
        (gain >= 0.3 * max(1, len(zs)) or glue or width)
    if rec and not improved:
        log.append(dict(iter="final", distance=round(distance(c1), 2), sig=_sig_count(c1),
                        changes=[("revert", "all", 0.0)]))
        rec, after, c1 = {}, before, c0
    merged = dict(base)
    if rec:
        merged["refmatch"] = 1                         # marker: tone already matched (Smart Album skips its tone EQ)
    if rec.get("eq"):
        merged["eq"] = [list(e) for e in base.get("eq", [])] + rec["eq"]
    for k in ("glue", "width"):
        if k in rec:
            merged[k] = rec[k]
    L.log(f"{os.path.basename(path)}: reference match – {rec or 'bez zmian'}, odległość "
          f"{distance(c0):.2f} -> {distance(c1):.2f} dB, {len(log)} iteracji", tag="ref")
    return dict(path=path, recipe=rec, merged=merged if rec else (base or None), plan=p, before=before, after=after,
                cmp_before=c0, cmp_after=c1, log=log, master=master_key, character=character)


def distance(cmp_):
    """One number for 'how far from the reference in tone' (dB, mean |zone diff|) – for verification."""
    return float(np.mean([abs(v) for v in cmp_["zones"].values()]))
