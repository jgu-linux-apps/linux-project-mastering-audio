"""Wspólne narzędzia: wczytywanie, głośność głośnych fragmentów, zabezpieczenie szczytów, resampling."""
import math
import os

import numpy as np
import soundfile as sf
from scipy import signal

from . import dsp

CEILING_DBTP = -1.0


DECODE_RATE = 48000      # fallback rate for ffmpeg decoding when ffprobe cannot read the file's own rate


def load(path):
    """WAV / FLAC / AIFF / MP3 / OGG przez libsndfile; reszta (M4A, AAC, Opus, MP4) przez ffmpeg."""
    try:
        x, fs = sf.read(path, dtype="float32", always_2d=True)
    except Exception:  # noqa: BLE001
        from .export import decode_native
        x, fs = decode_native(path, DECODE_RATE)
    if x.shape[1] > 2:
        x = x[:, :2]
    return finite(x, path), fs


def finite(x, path=""):
    """Uszkodzone próbki (NaN / nieskończoność w plikach float) -> cisza; plik bez żadnej poprawnej próbki = błąd.
    Bez tego jeden zły plik dawał w wyniku ciszę albo ogłuszający impuls."""
    import numpy as _np
    ok = _np.isfinite(x)
    if ok.all():
        return x
    if not ok.any():
        raise ValueError("no valid audio samples (NaN / Inf)")
    from .. import log as _L
    _L.log(f"{os.path.basename(path)}: {int((~ok).sum())} uszkodzonych próbek (NaN/Inf) zastąpiono ciszą", "warn",
           tag="load")
    return _np.where(ok, x, 0.0).astype(x.dtype)


def loud_level(x, fs):
    """Głośność głośnych fragmentów: 95. percentyl short-term (3 s) LUFS."""
    st = dsp.short_term(x, fs, 0.5)
    st = st[st > -70]
    if st.size == 0:
        return -70.0
    return float(np.percentile(st, 95))


def safety_limit(x, fs, ceiling=CEILING_DBTP):
    """Ostateczne zabezpieczenie po zmianie częstotliwości (zwykle nic nie robi)."""
    if dsp.true_peak_db(x) <= ceiling:
        return x
    y, _ = dsp.limiter(x, fs, ceiling - 0.05)
    return y


def to_rate(x, fs, new_fs):
    if fs == new_fs:
        return x
    g = math.gcd(int(fs), int(new_fs))
    return signal.resample_poly(x.astype(np.float64), new_fs // g, fs // g, axis=0).astype(np.float32)


def atomic_write(path, data, fs, subtype="FLOAT"):
    """Zapis do cache przez unikalny plik tymczasowy (pid + losowy sufiks) i os.replace – kilka procesów
    roboczych może liczyć ten sam plik naraz; wcześniej wspólna nazwa .tmp.wav kończyła się błędem."""
    import soundfile as _sf
    import uuid
    tmp = f"{path}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.wav"
    try:
        _sf.write(tmp, data, fs, subtype=subtype)
        os.replace(tmp, path)
    except BaseException:
        try:                                   # np. brak miejsca na dysku – nie zostawiaj połówki pliku
            os.remove(tmp)
        except OSError:
            pass
        raise



def atomic_json(path, obj):
    """JSON cache entry written via a unique temp file + os.replace (several pool workers may write at once)."""
    import json
    import uuid
    tmp = f"{path}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(tmp, "w") as f:
            json.dump(obj, f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


CACHE_ROOT = os.path.join(os.path.expanduser("~/.cache"), "linux-project-mastering-audio")
# 0.29: working files a project still uses (e.g. the VOCALS mix handed to ALBUM) – never pruned like the cache
DATA_ROOT = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"),
                         "linux-project-mastering-audio")


def touch(path):
    """Znacznik „użyte” wpisu cache (sprzątanie usuwa najdawniej używane)."""
    try:
        os.utime(path)
    except OSError:
        pass


def _entry_info(p):
    if os.path.isfile(p):
        st = os.stat(p)
        return st.st_size, st.st_mtime
    size, mt = 0, os.stat(p).st_mtime
    for dp, _dn, fn in os.walk(p):
        for f in fn:
            try:
                st = os.stat(os.path.join(dp, f))
            except OSError:
                continue
            size += st.st_size
            mt = max(mt, st.st_mtime)
    return size, mt


def prune_cache(root=CACHE_ROOT, max_gb=20.0, max_age_days=30, keep_h=24):
    """Sprzątanie cache przy starcie (w tle). Wszystko w cache da się odtworzyć (rendery, kopie naprawy i Doctora,
    podglądy). Usuwa: osierocone pliki .tmp.wav (> 1 h), wpisy nieużywane > max_age_days, a gdy cache przekracza
    max_gb – najdawniej używane, nigdy nie młodsze niż keep_h godzin. -> (usunięte wpisy, zwolnione MB)."""
    import shutil
    import time
    now = time.time()
    if not os.path.isdir(root):
        return 0, 0
    entries, removed, freed = [], 0, 0
    derived = []                       # 1.2.0: edit_/shift_ variants inside render dirs (every edit leaves one)
    for sub in os.listdir(root):
        d = os.path.join(root, sub)
        if not os.path.isdir(d):
            continue
        for e in os.scandir(d):
            if e.is_dir():
                try:
                    for f in os.scandir(e.path):
                        if f.name.startswith(("edit_", "shift_")):
                            st_ = f.stat()
                            derived.append([st_.st_mtime, st_.st_size, f.path])
                except OSError:
                    pass
            try:
                if e.name.endswith((".tmp.wav", ".tmp")) and now - e.stat().st_mtime > 3600:
                    freed += e.stat().st_size
                    os.remove(e.path)
                    removed += 1
                    continue
                size, mt = _entry_info(e.path)
            except OSError:
                continue
            entries.append([mt, size, e.path])
    total = sum(x[1] for x in entries)
    # derived files go first: unused > keep_h -> removed (cheap to rebuild); the rendered master (dry/wet) stays
    derived.sort()
    for x in derived:
        if now - x[0] > keep_h * 3600:
            try:
                os.remove(x[2])
            except OSError:
                continue
            removed += 1
            freed += x[1]
            total -= x[1]

    def drop(x):
        nonlocal removed, freed, total
        try:
            shutil.rmtree(x[2]) if os.path.isdir(x[2]) else os.remove(x[2])
        except OSError:
            return
        removed += 1
        freed += x[1]
        total -= x[1]
    entries.sort()
    for x in entries:
        if now - x[0] > max_age_days * 86400:
            drop(x)
    limit = max_gb * 1024 ** 3
    if total > limit:
        for x in entries:
            if total <= limit * 0.8:
                break
            if os.path.exists(x[2]) and now - x[0] > keep_h * 3600:
                drop(x)
    return removed, freed // (1024 * 1024)
