"""Smart Batch Processing (Vocals, 0.26): many vocal files -> finished files + report, one file at a time per worker.

Every file is analyzed on its own:
  * what it is – singing, speech or not a vocal at all (instrument / full mix / noise);
  * the preset follows that and the project's context: singing -> the vocal style chosen in the project,
    speech -> Podcast, not a vocal -> Sample (level only, the sound is not touched);
  * Smart Audio Repair (copy) + Smart Vocal Processing 0.23 (inside render_track) + Smart Vocal Cleanup;
  * the processed vocal (dry + the preset's own reverb/echo amount) is written as a NEW file, WAV 24 bit,
    never over an existing file. A broken file is reported and skipped – the queue goes on.
Memory: one file in memory per worker (analysis chunked); the workers are capped by free RAM (jobs.workers())."""
import math
import os
import time

import numpy as np
from scipy import signal

from . import cleanup as CL
from . import dsp
from . import vocal as V
from .. import log as L

MIN_S = 0.5
SPEECH, SINGING, OTHER = "speech", "singing", "other"


def classify(x, fs):
    """-> (kind, details). Pitch track at 16 kHz: share of voiced frames among the sounding ones and how long
    the voiced stretches last (singing holds notes, speech is short syllables). Wide stereo + little voicing
    = not a vocal recording."""
    m = x.mean(axis=1) if x.ndim == 2 else x
    g = math.gcd(int(fs), 16000)
    m16 = signal.resample_poly(m, 16000 // g, int(fs) // g).astype(np.float32)
    f0, hop = V.detect_pitch(m16, 16000)
    db, _ = CL._mono_frames_db(m16[:, None], 16000)
    n = min(len(f0), len(db))
    f0, db = f0[:n], db[:n]
    sounding = db > max(float(np.percentile(db, 95)) - 30, -60)
    voiced = (f0 > 0) & sounding
    frac = float(voiced.sum() / max(1, sounding.sum()))
    runs = [(e - s) * hop / 16000 for s, e in CL._runs(voiced) if (e - s) * hop / 16000 >= 0.05]
    med = float(np.median(runs)) if runs else 0.0
    long_share = float(sum(r for r in runs if r >= 0.4) / max(1e-9, sum(runs))) if runs else 0.0
    width = -99.0
    if x.ndim == 2 and x.shape[1] >= 2:
        mid = float(np.mean(((x[:, 0] + x[:, 1]) * 0.5) ** 2))
        side = float(np.mean(((x[:, 0] - x[:, 1]) * 0.5) ** 2))
        width = 10 * math.log10((side + 1e-12) / (mid + 1e-12))
    det = dict(voiced=round(frac, 2), run=round(med, 2), long=round(long_share, 2), width=round(width, 1))
    if frac < 0.15 or (width > -12 and frac < 0.9) or (width > -20 and frac < 0.7):     # mix / instrument, not a vocal take
        return OTHER, det
    if med >= 0.3 or long_share >= 0.45:
        return SINGING, det
    return SPEECH, det


def pick_preset(kind, ctx_preset):
    if kind == OTHER:
        return "sample"
    if kind == SPEECH:                                     # rap project: rhythmic speech is rap
        return "rap" if ctx_preset == "rap" else "podcast"
    return ctx_preset if ctx_preset not in ("podcast", "sample") else "studio"


def unique_path(out_dir, stem, ext=".wav"):
    p = os.path.join(out_dir, stem + ext)
    k = 2
    while os.path.exists(p):
        p = os.path.join(out_dir, f"{stem} ({k}){ext}")
        k += 1
    return p


def process_file(path, out_dir, ctx_preset="studio", manual=None, do_clean=True, preset=None):
    """Process-pool job for one file. Never raises: -> report dict(status ok | skipped | error, …)."""
    t0 = time.time()
    name = os.path.basename(path)
    r = dict(path=path, name=name, status="error", out=None, kind=None, preset=None, repair=[], clean=None,
             error="", seconds=0.0)
    try:
        try:
            x, fs = V.load_vocal(path)                     # WAV/FLAC/MP3/… (common.load)
        except Exception as e:  # noqa: BLE001
            r.update(status="error", error="unreadable", detail=f"{type(e).__name__}")
            L.log(f"{name}: batch – unreadable ({e})", "error", tag="batch")
            return r
        if len(x) / fs < MIN_S:
            r.update(status="skipped", error="too_short")
            return r
        r["lufs_in"] = float(dsp.integrated_lufs(x, fs))        # do odsłuchu Przed/Po na równym poziomie
        if float(np.abs(x).max()) < 1e-4:
            r.update(status="skipped", error="silent")
            return r
        if preset:                                         # a track from the project keeps its own preset
            kind = None
        else:
            kind, det = classify(x, fs)
            r["details"] = det
            preset = pick_preset(kind, ctx_preset)
        r.update(kind=kind, preset=preset)
        if kind == OTHER:                                  # not a vocal: its sound is not touched (level only)
            do_clean = False
        del x
        src = path
        if do_clean:
            rp, r["repair"] = CL.repair_path(path)
            src = rp or path
        dry, wet, _dur = V.render_track(src, preset, fs, manual if preset == "manual" else None)
        ops = []
        if do_clean:
            op, res = CL.cleanup_path(src)
            r["clean"] = dict(head=res["head"], tail_cut=max(0.0, res["dur"] - res["tail"]) if op else 0.0,
                              gaps=len(res["gaps"]) if op else 0, notes=res["notes"])
            if op:
                ops.append(op)
        ready = V.prepare_track(dry, wet, ops, {}, 0.0, name) if ops else dict(dry=dry, wet=wet)
        p = V.get_preset(preset, manual)
        os.makedirs(out_dir, exist_ok=True)
        stem = os.path.splitext(name)[0]
        out = unique_path(out_dir, f"{stem} – PMA {preset}")
        res = V.merge([dict(dry=ready["dry"], wet=ready["wet"], volume_db=0.0, fx=p.fx_default)], out, fs, "wav24")
        r.update(status="ok", out=out, lufs=res["lufs"], tp=res["true_peak"], limited=res["limited_db"])
    except Exception as e:  # noqa: BLE001 – one bad file must not stop the queue
        r.update(status="error", error=f"{type(e).__name__}: {e}")
        L.log(f"{name}: batch – {r['error']}", "error", tag="batch")
    r["seconds"] = round(time.time() - t0, 1)
    return r


def report_text(results, tr):
    """Plain-language report (also saved as a .txt next to the results)."""
    ok = [r for r in results if r["status"] == "ok"]
    lines = [tr("sb_rep_head", ok=len(ok), n=len(results)), ""]
    for r in results:
        if r["status"] != "ok":
            why = (tr("sb_why_no_memory", need=r.get("need", 0), free=r.get("free", 0)) if r["error"] == "no_memory"
                   else tr("sb_why_" + r["error"]) if r["error"] in ("too_short", "silent", "unreadable") else r["error"])
            lines.append(f"✗ {r['name']}: {tr('sb_skipped')} – {why}")
            continue
        what = tr("sb_kind_" + r["kind"]) if r["kind"] else tr("sb_kind_track")
        parts = [f"{what} → {tr('vp_' + r['preset'])}"]
        fixed = sum(x["n"] for x in r["repair"] if x["fixed"])
        if fixed:
            parts.append(tr("sb_fixed", n=fixed))
        c = r.get("clean")
        if c and (c["head"] or c["tail_cut"] or c["gaps"]):
            parts.append(tr("sb_cleaned", head=c["head"], tail=c["tail_cut"], gaps=c["gaps"]))
        parts.append(f"{r['lufs']:.1f} LUFS, {r['tp']:+.1f} dBTP")
        lines.append(f"✓ {r['name']}: " + "; ".join(parts))
        lines.append(f"    → {os.path.basename(r['out'])}")
        for x in [x for x in r["repair"] if not x["fixed"]][:8]:
            lines.append(f"    ⚠ {int(x['t'] // 60)}:{x['t'] % 60:04.1f} – {tr('sc_warn_' + x['kind'])}")
    return "\n".join(lines)


def mix_set(parts, fs=48000):
    """Odsłuch „Wszystkie razem”: parts = [(plik, przesunięcie_s, głośność_dB)] -> (wav w cache, LUFS).
    Pliki wczytywane po kolei (w pamięci tylko suma + jeden plik), szczyty zabezpieczone jak przy scalaniu."""
    import hashlib
    import soundfile as sf
    from .common import atomic_write
    key = hashlib.sha1(repr([(p, round(o, 3), round(g, 2), os.path.getmtime(p)) for p, o, g in parts]
                            + [fs]).encode()).hexdigest()[:16]
    d = os.path.join(CL.CACHE, "..", "batch_mix")
    out = os.path.abspath(os.path.join(d, f"{key}.wav"))
    if not os.path.exists(out):
        mix = np.zeros((0, 2), np.float32)
        for p, off, g in parts:
            x, _ = V.load_vocal(p, fs)
            i = max(0, int(round(off * fs)))
            if i + len(x) > len(mix):
                mix = np.concatenate([mix, np.zeros((i + len(x) - len(mix), 2), np.float32)])
            mix[i:i + len(x)] += x * np.float32(dsp.undb(g))
            del x
        if dsp.true_peak_db(mix) > V.CEILING_DBTP:
            mix, _ = dsp.limiter(mix, fs, V.CEILING_DBTP - 0.05, lookahead_ms=1.5, release_ms=60)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        atomic_write(out, mix, fs, "FLOAT")
    y, _ = sf.read(out, dtype="float32", always_2d=True)
    return out, float(dsp.integrated_lufs(y, fs))
