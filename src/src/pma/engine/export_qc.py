"""Smart Export & Quality Check (Album, 0.26): technical checks BEFORE export (source format, levels vs the chosen
profile, length, metadata, settings) and verification of the generated files AFTER export (decodable, format of
the profile, real LUFS / true peak, complete length, tags, cover, CUE).

It does not repeat Mastering Doctor (sound diagnosis) nor normalization – it reads the analysis that already
exists (NormInfo) and the plan of normalize.py. Findings: dict(key, sev, track, args, fix) with
sev ok | info | fix (corrected automatically / by "Apply") | warn (needs the user's decision)."""
import json
import os
import shutil
import subprocess

import numpy as np
import soundfile as sf

from . import dsp
from . import normalize as N
from .common import load

FFPROBE = shutil.which("ffprobe") or "ffprobe"
CD_MAX_S = 79 * 60 + 57          # Red Book: 79:57 on a CD-R
CD_MIN_TRACK_S = 4.0
SHORT_S = 10.0
LEAD_SIL_S, TAIL_SIL_S = 2.0, 6.0
GAIN_WARN_DB = 3.0               # expected peak reduction by the limiter (same idea as N.SQUASH_WARN_DB)
LOSSY = (".mp3", ".m4a", ".aac", ".ogg", ".opus", ".mp4")


def _f(key, sev, track=None, fix=None, **args):
    return dict(key=key, sev=sev, track=track, args=args, fix=fix)


def source_format(path):
    """(samplerate, channels, bit depth or None, lossy?)"""
    lossy = os.path.splitext(path)[1].lower() in LOSSY
    try:
        i = sf.info(path)
        bits = {"PCM_16": 16, "PCM_24": 24, "PCM_32": 32, "FLOAT": 32, "DOUBLE": 64, "PCM_U8": 8, "PCM_S8": 8}
        return i.samplerate, i.channels, bits.get(i.subtype), lossy or i.format in ("MPEG", "OGG")
    except Exception:  # noqa: BLE001
        p = _probe(path)
        a = next((s for s in p.get("streams", []) if s.get("codec_type") == "audio"), {})
        return int(a.get("sample_rate", 0) or 0), int(a.get("channels", 0) or 0), None, True


def _silence_edges(path):
    x, fs = load(path)
    m = np.abs(x).max(axis=1)
    hot = np.flatnonzero(m > 10 ** (-60 / 20))
    if not len(hot):
        return None, None
    return hot[0] / fs, (len(m) - hot[-1]) / fs


def pre_check(items, target, mode, manual, formats, wav_quality, meta, cover_px, one_file, out_dir):
    """items: [(original_path, NormInfo)] – the material that goes to normalization (NormInfo may be a Doctor copy).
    cover_px: (w, h) or None. Process-pool / thread job (reads only headers + edges). -> findings list."""
    out = []
    infos = [i for _p, i in items]
    ok = [i for i in infos if not i.error]
    ceil = N.ceiling(target, manual)
    tval = N.target_value(target, manual)
    pl = N.plan(ok, target, mode, manual)
    stems = {}
    for orig, i in items:
        name = os.path.basename(orig)
        if i.error:
            out.append(_f("unreadable", "warn", name))
            continue
        stems.setdefault(os.path.splitext(name)[0].lower(), []).append(name)
        fs, ch, bits, lossy = source_format(orig)
        if lossy:
            out.append(_f("src_lossy", "warn", name))
        if fs and fs < 44100:
            out.append(_f("src_low_rate", "warn", name, fs=fs))
        elif fs and fs != 44100 and wav_quality == "cd" and "wav" in formats:
            out.append(_f("src_resample", "info", name, fs=fs))
        if bits and bits < 16:
            out.append(_f("src_low_bits", "warn", name, bits=bits))
        if ch == 1:
            out.append(_f("src_mono", "info", name))
        elif ch > 2:
            out.append(_f("src_multich", "info", name, ch=ch))
        if i.duration < SHORT_S:
            out.append(_f("short", "warn" if i.duration < CD_MIN_TRACK_S and target == "cd" else "info", name,
                          s=i.duration))
        if i.lufs < -69:
            out.append(_f("silent", "warn", name))
            continue
        lead, tail = _silence_edges(i.path)
        if lead is not None and lead > LEAD_SIL_S:
            out.append(_f("lead_silence", "info", name, s=lead))
        if tail is not None and tail > TAIL_SIL_S:
            out.append(_f("tail_silence", "info", name, s=tail))
        if i.true_peak > 0.0:
            out.append(_f("src_over", "info", name, tp=i.true_peak, ceil=ceil))   # the limiter handles it
        kind, val = pl.get(i.path, ("lufs", tval))
        lufs_after = N.predicted_lufs(i, kind, val)
        gain = lufs_after - i.lufs
        squash = i.true_peak + gain - ceil
        if squash > GAIN_WARN_DB:
            out.append(_f("will_squash", "warn", name, db=squash, gain=gain))
        if target in ("loud", "cd") and i.lra < 3.0:
            out.append(_f("low_lra", "info", name, lra=i.lra))
        if i.lra > 18.0 and target in ("streaming", "apple"):
            out.append(_f("high_lra", "info", name, lra=i.lra))
    for names in stems.values():
        if len(names) > 1:
            out.append(_f("dup_names", "warn", ", ".join(names)))
    total = sum(i.duration for i in ok)
    if target == "cd" and total > CD_MAX_S:
        out.append(_f("cd_too_long", "warn", None, m=total / 60))
    # profile requirements -> safe automatic setting corrections
    if "wav" in formats:
        if target == "cd" and wav_quality != "cd":
            out.append(_f("cd_needs_16", "fix", None, fix=("wav_quality", "cd")))
        if target == "apple" and wav_quality == "cd":
            out.append(_f("apple_24", "fix", None, fix=("wav_quality", "hires")))
    if target == "apple" and formats == ["mp3"]:
        out.append(_f("apple_mp3", "info", None))
    if not (meta.get("artist") and meta.get("album")):
        out.append(_f("no_tags", "info", None))
    lossy_out = any(f in formats for f in ("mp3", "mp4"))
    if lossy_out and not cover_px:
        out.append(_f("no_cover", "info", None))
    elif cover_px:
        w, h = cover_px
        if min(w, h) < (1400 if target == "apple" else 500):
            out.append(_f("cover_small", "warn" if target == "apple" else "info", None, w=w, h=h))
        if abs(w - h) > 0.02 * max(w, h):
            out.append(_f("cover_square", "info", None, w=w, h=h))
    if os.path.isdir(out_dir) and any(os.scandir(out_dir)):
        out.append(_f("out_exists", "info", None, d=os.path.basename(out_dir)))
    if not any(f["sev"] in ("warn", "fix") for f in out) and ok:
        out.insert(0, _f("pre_ok", "ok", None, n=len(ok), t=tval, c=ceil))
    return out


def _probe(path):
    try:
        p = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path],
                           capture_output=True, check=True, timeout=60)
        return json.loads(p.stdout or b"{}")
    except Exception:  # noqa: BLE001
        return {}


# what each export setting promises (0.29 stage 7: checked against the real file, not only the settings)
WAV_BITS = {"cd": ("PCM_16",), "hires": ("PCM_24",), "32": ("PCM_32", "FLOAT"), "float": ("FLOAT", "PCM_32")}
CONTAINER = {"wav": ("WAV", "WAVEX", "RF64"), "flac": ("FLAC",)}
CODEC = {"mp3": "mp3", "mp4": "aac", "flac": "flac"}
GAP_S, GAP_DB = 2.0, -70.0       # an unexpected hole: >= 2 s below -70 dBFS inside the song (not at the edges)
CLIP_MIN = 4                     # flat full-scale runs (smart.flat_runs) – smooth tops are not clipping


def _gaps(x, fs, src_gaps=None):
    """Silent holes inside the file (seconds where they start). Edges are not holes."""
    hop = int(fs * 0.05)
    m = np.abs(x).max(axis=1) if x.ndim > 1 else np.abs(x)
    n = len(m) // hop
    if n < 3:
        return []
    fr = m[:n * hop].reshape(n, hop).max(axis=1)
    loud = np.flatnonzero(fr > 10 ** (GAP_DB / 20))
    if not len(loud):
        return []
    quiet = fr <= 10 ** (GAP_DB / 20)
    out, i, need = [], int(loud[0]), int(GAP_S / 0.05)
    while i <= loud[-1]:
        if quiet[i]:
            j = i
            while j <= loud[-1] and quiet[j]:
                j += 1
            if j - i >= need:
                out.append(round(i * 0.05, 1))
            i = j
        else:
            i += 1
    return out


def _clips(x):
    from .smart import flat_runs
    y = x if x.ndim > 1 else x[:, None]
    n = 0
    for c in range(y.shape[1]):
        col = y[:, c]
        n += len(flat_runs(col, 0.999, min_len=CLIP_MIN)) if float(np.max(np.abs(col))) >= 0.999 else 0
    return n


def _wav_short(path):
    """RIFF/WAVE: bytes the header promises in the data chunk minus what is really in the file (> 0 = cut short)."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(1 << 16)
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            return 0
        i = 12
        while i + 8 <= len(head):
            cid, size = head[i:i + 4], int.from_bytes(head[i + 4:i + 8], "little")
            if cid == b"data":
                if size == 0xFFFFFFFF:            # RF64 / streaming header: size unknown
                    return 0
                return max(0, size - (os.path.getsize(path) - (i + 8)))
            i += 8 + size + (size & 1)
    except OSError:
        pass
    return 0


def check_file(path, fmt, wav_quality, src_fs, src_dur, expect_lufs, ceil, tags, cover, kind, src_gaps=None):
    """Process-pool job: one generated file -> (findings, measured dict). Never raises.
    Checks the REAL file against the chosen settings: container/codec, sample rate, bit depth, channels, length
    (a file cut short: WAV by its RIFF data-chunk size, FLAC by its header frame count; MP3/AAC only by the
    decoded length vs the source), decodability, LUFS / True Peak / LRA, flat clipping, silent holes,
    tags and cover. sev 'warn' = does not meet the settings (critical keys in report.CRITICAL), 'info' = note."""
    name = os.path.basename(path)
    out = []
    if not os.path.exists(path) or os.path.getsize(path) < 1024:
        return [_f("post_missing", "warn", name)], {}
    try:
        x, fs = load(path)
    except Exception:  # noqa: BLE001
        return [_f("post_undecodable", "warn", name)], {}
    if x is None or len(x) == 0:
        return [_f("post_undecodable", "warn", name)], {}
    p = _probe(path)
    a = next((s for s in p.get("streams", []) if s.get("codec_type") == "audio"), {})
    dur = len(x) / fs
    m = dict(lufs=float(dsp.integrated_lufs(x, fs)), tp=float(dsp.true_peak_db(x)), dur=dur, fs=fs)
    try:
        m["lra"] = float(dsp.loudness_range(x, fs))
    except Exception:  # noqa: BLE001
        pass
    info = None
    try:
        info = sf.info(path)
    except Exception:  # noqa: BLE001
        pass
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    # container / codec of the chosen format
    if fmt in CONTAINER:
        if info is None or info.format not in CONTAINER[fmt]:
            out.append(_f("post_format", "warn", name, got=(info.format if info else a.get("codec_name") or "?"),
                          want=fmt.upper()))
    else:
        codec = a.get("codec_name", "")
        if codec != CODEC.get(fmt, codec):
            out.append(_f("post_format", "warn", name, got=codec or "?", want=CODEC.get(fmt, fmt)))
        br = int(a.get("bit_rate", 0) or p.get("format", {}).get("bit_rate", 0) or 0)
        want_br = 320000 if fmt == "mp3" else 256000
        if br and br < want_br * 0.85:
            out.append(_f("post_bitrate", "warn", name, got=br // 1000, want=want_br // 1000))
    if ext and fmt and ext != {"mp4": "m4a"}.get(fmt, fmt) and not (fmt == "mp4" and ext == "mp4"):
        out.append(_f("post_ext", "info", name, got=ext, want=fmt))
    # sample rate + bit depth promised by the WAV quality setting (lossless only)
    if fmt == "wav":
        want_rate = 44100 if wav_quality == "cd" else src_fs
        if want_rate and fs != want_rate:
            out.append(_f("post_rate", "warn", name, got=fs, want=want_rate))
        want_bits = WAV_BITS.get(wav_quality, WAV_BITS["hires"])
        sub = info.subtype if info else "?"
        if sub not in want_bits:
            out.append(_f("post_bits", "warn", name, got=sub, want=want_bits[0]))
        m["bits"] = sub
    elif fmt == "flac" and info is not None:
        m["bits"] = info.subtype
    short = _wav_short(path) if fmt == "wav" else 0
    if short and info is not None:
        per = max(1, info.channels * {"PCM_16": 2, "PCM_24": 3}.get(info.subtype, 4))
        out.append(_f("post_truncated", "warn", name, got=len(x) / fs, want=len(x) / fs + short / per / fs))
    elif fmt in CONTAINER and info is not None and info.frames and info.frames - len(x) > fs * 0.05:
        out.append(_f("post_truncated", "warn", name, got=len(x) / fs, want=info.frames / fs))
    chans = int(a.get("channels", 0) or (info.channels if info else 2))
    m["ch"] = chans
    if chans != 2 and kind != "mono":
        out.append(_f("post_channels", "info", name, ch=chans))
    # completeness (lossy codecs add up to ~50 ms of padding)
    tol = 0.08 if fmt in ("wav", "flac") else 0.15
    if src_dur and abs(dur - src_dur) > tol:
        out.append(_f("post_length", "warn", name, got=dur, want=src_dur))
    # real levels
    if m["tp"] > ceil + 0.3:
        out.append(_f("post_tp", "warn", name, tp=m["tp"], ceil=ceil))
    if expect_lufs is not None and abs(m["lufs"] - expect_lufs) > 1.0:
        out.append(_f("post_lufs", "warn", name, got=m["lufs"], want=expect_lufs))
    nc = _clips(x)
    m["clips"] = nc
    if nc:
        out.append(_f("post_clip", "warn", name, n=nc))
    holes = [g for g in _gaps(x, fs) if not src_gaps or all(abs(g - s0) > 1.0 for s0 in src_gaps)]
    if holes:
        out.append(_f("post_gap", "info", name, at=", ".join(f"{g:.0f} s" for g in holes[:4])))
    # metadata + cover
    have = {k.lower(): v for k, v in (p.get("format", {}).get("tags") or {}).items()}
    for k, v in (a.get("tags") or {}).items():
        have.setdefault(k.lower(), v)
    missing = [k for k in ("title", "artist", "album") if tags.get(k) and not str(have.get(k, "")).strip()]
    if missing:
        out.append(_f("post_tags", "warn", name, tags=", ".join(missing)))
    if cover and fmt in ("mp3", "mp4") and not any(s.get("codec_type") == "video" for s in p.get("streams", [])):
        out.append(_f("post_cover", "warn", name))
    del x
    return out, m


def check_cue(img):
    """One-file album: WAV + CUE present, CUE names the WAV and lists every track."""
    out = []
    wav, cue = img.get("path"), img.get("cue")
    if not (wav and os.path.exists(wav)):
        return [_f("post_missing", "warn", os.path.basename(wav or "album.wav"))]
    if not (cue and os.path.exists(cue)):
        return [_f("cue_missing", "warn", os.path.basename(cue or "album.cue"))]
    txt = open(cue, encoding="utf-8", errors="replace").read()
    if os.path.basename(wav) not in txt:
        out.append(_f("cue_ref", "warn", os.path.basename(cue)))
    n = txt.count("TRACK ")
    if img.get("tracks") and n != img["tracks"]:
        out.append(_f("cue_tracks", "warn", os.path.basename(cue), got=n, want=img["tracks"]))
    return out


def summary_counts(findings):
    return {s: sum(1 for f in findings if f["sev"] == s) for s in ("ok", "info", "fix", "warn")}


def report_lines(findings, tr, head_key):
    lines = [tr(head_key)]
    mark = {"ok": "✓", "info": "·", "fix": "→", "warn": "!"}
    for f in findings:
        a = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in f["args"].items()}
        who = f"{f['track']}: " if f["track"] else ""
        lines.append(f"  {mark[f['sev']]} {who}{tr('qc_' + f['key'], **a)}")
        hint = tr('qch_' + f['key'])
        if hint and hint != 'qch_' + f['key'] and f["sev"] in ("warn", "fix", "info"):
            lines.append(f"      {hint}")
    return lines
