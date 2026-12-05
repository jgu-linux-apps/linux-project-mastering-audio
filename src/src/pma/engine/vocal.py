"""Mastering ścieżek wokalu (styl BandLab): EQ, de-esser, kompresja, nasycenie, blask
+ efekty (pogłos / echo) renderowane OSOBNO jako ścieżka „wet”, żeby suwak efektu
i suwak głośności działały na żywo, a scalenie dawało identyczny wynik."""
import hashlib
import json
import math
import os
import time
from dataclasses import dataclass, field

import numpy as np
import soundfile as sf
from scipy import signal

from . import dsp
from . import smart as SM
from .common import atomic_write
from .. import log as L
from ..i18n import count

WORK_LUFS = -22.0      # poziom roboczy przed kompresją
DRY_LUFS = -20.0       # poziom każdej przetworzonej ścieżki (suwak 0 dB = ten poziom)
CEILING_DBTP = -1.0
CACHE = os.path.join(os.path.expanduser("~/.cache"), "linux-project-mastering-audio", "vocal")


@dataclass
class VocalPreset:
    key: str
    hp: float
    eq: list
    deess: float              # próg de-essera (dB nad średnią pasma) – mniejszy = mocniej
    comp_thr: float
    comp_ratio: float
    attack_ms: float
    release_ms: float
    saturation: float
    reverb: dict = field(default_factory=dict)   # size_s, predelay_ms, damp_hz, mix
    delay: dict = field(default_factory=dict)    # time_ms, feedback, pingpong, mix
    fx_default: int = 20      # domyślna pozycja suwaka pogłosu/echa (0–100)
    tune: float = 0.0         # korekcja wysokości (auto-tune): 0 = wył., 1 = twarda (efekt „robota”)
    deess_f0: float = 5500.0  # dolna granica pasma de-essera (Smart przesuwa ją tam, gdzie są głoski „s”)


PRESETS = {
    "studio": VocalPreset(
        "studio", hp=90, eq=[("peak", 300, -2.0, 1.2), ("peak", 3500, 2.0, 1.0), ("high", 12000, 2.5, 0.7)],
        deess=6.0, comp_thr=-24, comp_ratio=3.0, attack_ms=8, release_ms=120, saturation=0.1,
        reverb=dict(size_s=1.3, predelay_ms=25, damp_hz=7000, mix=1.0), delay={}, fx_default=15),
    "radio": VocalPreset(
        "radio", hp=100, eq=[("peak", 350, -2.5, 1.2), ("peak", 2500, 3.0, 0.9), ("high", 11000, 4.0, 0.7)],
        deess=4.5, comp_thr=-26, comp_ratio=4.0, attack_ms=4, release_ms=90, saturation=0.2,
        reverb=dict(size_s=0.9, predelay_ms=15, damp_hz=8000, mix=0.6),
        delay=dict(time_ms=110, feedback=0.0, pingpong=False, mix=0.5), fx_default=20),
    "warm": VocalPreset(
        "warm", hp=70, eq=[("peak", 180, 1.5, 0.9), ("peak", 450, -1.5, 1.2), ("peak", 3000, 1.0, 1.0),
                           ("high", 9000, -1.0, 0.7)],
        deess=6.0, comp_thr=-24, comp_ratio=2.5, attack_ms=15, release_ms=180, saturation=0.35,
        reverb=dict(size_s=2.2, predelay_ms=35, damp_hz=5500, mix=1.0), delay={}, fx_default=28),
    "space": VocalPreset(
        "space", hp=110, eq=[("peak", 300, -2.0, 1.2), ("peak", 4000, 1.5, 1.0), ("high", 11000, 3.0, 0.7)],
        deess=5.0, comp_thr=-25, comp_ratio=3.0, attack_ms=8, release_ms=140, saturation=0.1,
        reverb=dict(size_s=3.2, predelay_ms=45, damp_hz=6500, mix=0.8),
        delay=dict(time_ms=375, feedback=0.38, pingpong=True, mix=0.55), fx_default=40),
    "rap": VocalPreset(
        "rap", hp=110, eq=[("peak", 400, -3.0, 1.2), ("peak", 4000, 3.5, 0.9), ("high", 10000, 2.0, 0.7)],
        deess=4.0, comp_thr=-27, comp_ratio=5.0, attack_ms=3, release_ms=70, saturation=0.3,
        reverb=dict(size_s=0.6, predelay_ms=10, damp_hz=8000, mix=0.6),
        delay=dict(time_ms=90, feedback=0.0, pingpong=False, mix=0.45), fx_default=12),
    "pop": VocalPreset(
        "pop", hp=100, eq=[("peak", 250, -2.0, 1.1), ("peak", 3000, 2.5, 1.0), ("high", 12000, 3.5, 0.7)],
        deess=4.5, comp_thr=-26, comp_ratio=4.0, attack_ms=5, release_ms=100, saturation=0.15,
        reverb=dict(size_s=1.4, predelay_ms=20, damp_hz=8000, mix=0.8),
        delay=dict(time_ms=180, feedback=0.15, pingpong=False, mix=0.35), fx_default=22),
    "acoustic": VocalPreset(
        "acoustic", hp=80, eq=[("peak", 250, -1.0, 1.0), ("peak", 3500, 1.0, 1.0), ("high", 12000, 1.5, 0.7)],
        deess=6.5, comp_thr=-22, comp_ratio=2.0, attack_ms=15, release_ms=160, saturation=0.05,
        reverb=dict(size_s=1.6, predelay_ms=20, damp_hz=7000, mix=1.0), delay={}, fx_default=18),
    "rnb": VocalPreset(
        "rnb", hp=85, eq=[("peak", 200, 1.0, 0.9), ("peak", 500, -1.5, 1.2), ("peak", 3500, 1.5, 1.0),
                          ("high", 11000, 2.0, 0.7)],
        deess=5.0, comp_thr=-25, comp_ratio=3.5, attack_ms=10, release_ms=150, saturation=0.25,
        reverb=dict(size_s=2.6, predelay_ms=40, damp_hz=6000, mix=1.0),
        delay=dict(time_ms=330, feedback=0.3, pingpong=True, mix=0.4), fx_default=30),
    "podcast": VocalPreset(
        "podcast", hp=90, eq=[("peak", 300, -2.5, 1.2), ("peak", 3000, 2.0, 1.0), ("high", 10000, 1.0, 0.7)],
        deess=4.0, comp_thr=-28, comp_ratio=4.0, attack_ms=5, release_ms=80, saturation=0.1,
        reverb={}, delay={}, fx_default=0),
    "autotune": VocalPreset(
        "autotune", hp=100, eq=[("peak", 300, -2.0, 1.1), ("peak", 3000, 2.5, 1.0), ("high", 12000, 3.0, 0.7)],
        deess=4.5, comp_thr=-26, comp_ratio=4.0, attack_ms=5, release_ms=90, saturation=0.15,
        reverb=dict(size_s=1.2, predelay_ms=20, damp_hz=8000, mix=0.8),
        delay=dict(time_ms=160, feedback=0.2, pingpong=True, mix=0.35), fx_default=22, tune=1.0),
    "lofi": VocalPreset(
        "lofi", hp=200, eq=[("peak", 1000, 2.0, 0.8), ("high", 7000, -6.0, 0.7)],
        deess=6.0, comp_thr=-26, comp_ratio=4.0, attack_ms=10, release_ms=120, saturation=0.5,
        reverb=dict(size_s=0.8, predelay_ms=10, damp_hz=4000, mix=0.7),
        delay=dict(time_ms=250, feedback=0.25, pingpong=False, mix=0.4), fx_default=25),
}
# SAMPLE: bez obróbki – np. kilka sekund innej piosenki do skreczowania; tylko wyrównany poziom, bez efektu
PRESETS["sample"] = VocalPreset("sample", hp=0, eq=[], deess=60.0, comp_thr=0.0, comp_ratio=1.0, attack_ms=10,
                                release_ms=100, saturation=0.0, reverb={}, delay={}, fx_default=0)
PRESET_ORDER = ["studio", "radio", "warm", "space", "rap", "pop", "acoustic", "rnb", "podcast", "lofi", "autotune",
                "sample", "manual"]
# 0.29: "raw" = no preset yet – a new file plays as recorded, NO preset DSP is computed until a preset is chosen.
# Only for a track's own list (tiles, menus and saved projects keep PRESET_ORDER).
PRESETS["raw"] = VocalPreset("raw", hp=0, eq=[], deess=60.0, comp_thr=0.0, comp_ratio=1.0, attack_ms=10,
                             release_ms=100, saturation=0.0, reverb={}, delay={}, fx_default=0)
TRACK_ORDER = ["raw"] + PRESET_ORDER

# MANUAL: suwaki w kaflach (zakładka Wokal). Wartości startowe = „Studio”.
MANUAL_DEFAULT = dict(lowcut=90.0, body=0.0, mud=-2.0, presence=2.0, air=2.5,
                      deess=50.0, comp_thr=-24.0, comp_ratio=3.0, attack=8.0, release=120.0, saturation=10.0,
                      reverb_size=1.3, predelay=25.0, echo_ms=0.0, echo_fb=0.0)
# (klucz, min, max, krok) – zakresy suwaków
MANUAL_RANGES = {
    "lowcut": (40, 250, 5), "body": (-6, 6, 0.5), "mud": (-8, 4, 0.5), "presence": (-6, 8, 0.5), "air": (-6, 8, 0.5),
    "deess": (0, 100, 5), "comp_thr": (-40, -10, 1), "comp_ratio": (1, 8, 0.5), "attack": (1, 50, 1),
    "release": (40, 400, 10), "saturation": (0, 60, 1),
    "reverb_size": (0, 4, 0.1), "predelay": (0, 100, 5), "echo_ms": (0, 600, 10), "echo_fb": (0, 0.7, 0.05),
}


def manual_preset(m):
    """Słownik z suwaków -> VocalPreset. Pogłos 0 s i echo 0 ms = wyłączone."""
    m = {**MANUAL_DEFAULT, **(m or {})}
    reverb = dict(size_s=m["reverb_size"], predelay_ms=m["predelay"], damp_hz=7000, mix=1.0) \
        if m["reverb_size"] >= 0.2 else {}
    delay = dict(time_ms=m["echo_ms"], feedback=m["echo_fb"], pingpong=m["echo_fb"] > 0.2, mix=0.5) \
        if m["echo_ms"] >= 20 else {}
    return VocalPreset(
        "manual", hp=m["lowcut"],
        eq=[("peak", 200, m["body"], 0.9), ("peak", 350, m["mud"], 1.2), ("peak", 3500, m["presence"], 1.0),
            ("high", 12000, m["air"], 0.7)],
        deess=9.0 - 0.07 * m["deess"] if m["deess"] > 0 else 60.0,     # 100% -> próg 2 dB, 0% -> praktycznie wyłączony
        comp_thr=m["comp_thr"], comp_ratio=m["comp_ratio"], attack_ms=m["attack"], release_ms=m["release"],
        saturation=m["saturation"] / 100.0, reverb=reverb, delay=delay, fx_default=20)


def get_preset(key, manual=None):
    return manual_preset(manual) if key == "manual" else PRESETS[key]


def fx_gain(fx):
    """Pozycja suwaka 0–100 -> wzmocnienie ścieżki wet (krzywa „na ucho”)."""
    fx = max(0.0, min(100.0, float(fx))) / 100.0
    return fx ** 1.6


# ----------------------------------------------------------------- przetwarzanie
def deesser(x, fs, thr_db, ratio=4.0, f0=5500):
    """Dynamiczne przyciszanie syczących głosek (s, sz, cz) w paśmie > f0."""
    x = np.asarray(x, dtype=np.float32)
    sos = signal.butter(2, f0, "highpass", fs=fs, output="sos")
    hb = signal.sosfilt(sos, x, axis=0).astype(np.float32, copy=False)
    blk = max(16, int(fs * 0.003))
    n = len(x)
    nb = (n + blk - 1) // blk

    def energy(a):                                   # średnia moc bloków, w paczkach (pamięć)
        out = np.empty(nb)
        step = 1 << 14
        for b0 in range(0, nb, step):
            seg = np.asarray(a[b0 * blk:min(n, (b0 + step) * blk)], dtype=np.float64)
            k = (len(seg) + blk - 1) // blk
            if len(seg) < k * blk:
                seg = np.vstack([seg, np.zeros((k * blk - len(seg), seg.shape[1]))])
            out[b0:b0 + k] = (seg.reshape(k, blk, -1) ** 2).mean(axis=(1, 2))
        return 10 * np.log10(out + 1e-12)
    e_hb = energy(hb)
    e_all = energy(x)
    rel = e_hb - e_all
    base = np.median(rel[e_all > e_all.max() - 40]) if np.any(e_all > e_all.max() - 40) else 0.0
    over = rel - (base + thr_db)
    gr = np.where(over > 0, -over * (1 - 1 / ratio), 0.0)
    gr = np.maximum(gr, -10.0)
    sm = np.empty_like(gr)
    g = 0.0
    aa, ar = math.exp(-blk / fs / 0.001), math.exp(-blk / fs / 0.06)
    for i, v in enumerate(gr.tolist()):
        g = aa * g + (1 - aa) * v if v < g else ar * g + (1 - ar) * v
        sm[i] = g
    gs = (10 ** (np.interp(np.arange(n), np.arange(nb) * blk + blk / 2, sm) / 20)).astype(np.float32)
    return (x + hb * (gs[:, None] - 1)).astype(np.float32)


# ----------------------------------------------------------------- auto-tune
def detect_pitch(m, fs, hop_s=0.01, fmin=70.0, fmax=1000.0, frame=2048, thr=0.45, block=256):
    """Wysokość (Hz) co hop_s s z autokorelacji; 0 = bezdźwięczne / cisza. m – sygnał mono.
    Liczone w paczkach po `block` ramek (float32) – pamięć stała (~kilkanaście MB) niezależnie od długości."""
    m = np.asarray(m, dtype=np.float32)
    hop = int(fs * hop_s)
    n = max(1, (len(m) - frame) // hop + 1)
    lo, hi = int(fs / fmax), min(frame - 2, int(fs / fmin))
    win = np.hanning(frame).astype(np.float32)
    f0 = np.zeros(n)
    peak = np.zeros(n)
    rms = np.zeros(n)
    base = np.arange(frame)[None, :]
    for s0 in range(0, n, block):
        k = np.arange(s0, min(n, s0 + block))
        fr = m[np.minimum(base + hop * k[:, None], len(m) - 1)] * win[None, :]
        ac = np.fft.irfft(np.abs(np.fft.rfft(fr, 2 * frame, axis=1)) ** 2, axis=1)[:, :frame]
        r = np.arange(len(k))
        lag = np.argmax(ac[:, lo:hi], axis=1) + lo
        peak[k] = ac[r, lag] / np.maximum(ac[:, 0], 1e-12)
        # dokładniej: interpolacja paraboliczna wokół szczytu
        a, b, c = ac[r, lag - 1], ac[r, lag], ac[r, np.minimum(lag + 1, frame - 1)]
        den = a - 2 * b + c
        with np.errstate(invalid="ignore", divide="ignore"):
            shift = np.where(np.abs(den) > 1e-12, 0.5 * (a - c) / den, 0.0)
        f0[k] = fs / (lag + shift)
        rms[k] = np.sqrt((fr.astype(np.float64) ** 2).mean(axis=1))
    loud = rms > rms.max() * 10 ** (-40 / 20) if rms.size else rms
    return np.where((peak > thr) & loud, f0, 0.0), hop


def autotune(x, fs, strength=1.0):
    """Ściąga wysokość głosu do najbliższego półtonu (strój równomiernie temperowany, A = 440 Hz).
    strength 1 = twarda korekcja (charakterystyczny „robotyczny” efekt).
    Metoda TD-PSOLA: znaczniki analizy co okres głosu, znaczniki syntezy co okres / współczynnik;
    przy każdym znaczniku syntezy wstawiane jest ziarno 2 okresów (okno Hanna) – czas trwania się nie zmienia."""
    x = as2d_f32(x)
    n = len(x)
    m = x.mean(axis=1)
    f0, hop = detect_pitch(m, fs)
    voiced = f0 > 0
    midi = np.where(voiced, 69 + 12 * np.log2(np.maximum(f0, 1e-6) / 440.0), 0.0)
    if voiced.sum() >= 3:                                   # wygładzenie pojedynczych błędów oktawy
        med = signal.medfilt(midi, 5)
        midi = np.where(voiced & (np.abs(midi - med) > 6), med, midi)
        f0 = np.where(voiced, 440.0 * 2 ** ((midi - 69) / 12), 0.0)
    ratio = np.where(voiced, 2 ** ((np.round(midi) - midi) * strength / 12), 1.0)
    frame_t = np.arange(len(f0)) * hop + 1024               # środek ramki analizy
    unv = int(fs * 0.01)                                    # pseudo-okres dla fragmentów bezdźwięcznych

    def at(t):
        k = min(len(f0) - 1, max(0, int(round((t - 1024) / hop))))
        return (int(round(fs / f0[k])) if f0[k] > 0 else unv), ratio[k]

    # znaczniki analizy: co okres, dopasowane do najbliższego maksimum przebiegu (spójna faza ziaren)
    marks, periods = [], []
    t = 0
    while t < n:
        T, _r = at(t)
        a, b = max(0, t - T // 4), min(n, t + T // 4 + 1)
        if b > a:
            t = a + int(np.argmax(np.abs(m[a:b])))
        marks.append(t)
        periods.append(T)
        t += max(T, 16)
    marks = np.array(marks)
    periods = np.array(periods)
    out = np.zeros((n, x.shape[1]))
    norm = np.zeros(n)
    ts = 0.0
    while ts < n:
        k = int(np.argmin(np.abs(marks - ts))) if len(marks) else 0
        T = int(periods[k])
        _T, r = at(ts)
        src = marks[k]
        g0, g1 = src - T, src + T
        d0 = int(round(ts)) - T
        lo = max(0, g0, g0 - d0)                            # wspólny zakres źródła i celu
        hi = min(n, g1, n - (d0 - g0))
        if hi > lo:
            w = np.hanning(2 * T)[lo - g0:hi - g0]
            dst = slice(lo + d0 - g0, hi + d0 - g0)
            out[dst] += x[lo:hi] * w[:, None]
            norm[dst] += w
        ts += max(T / r, 16)
    y = out / np.maximum(norm, 1e-3)[:, None]
    y = np.where(norm[:, None] > 1e-3, y, x)
    return y.astype(np.float32), float(voiced.mean()) if voiced.size else 0.0


def as2d_f32(x):
    x = np.asarray(x, dtype=np.float32)
    return x[:, None] if x.ndim == 1 else x


def _reverb_ir(fs, size_s, predelay_ms, damp_hz, seed=11):
    rng = np.random.default_rng(seed)
    n = int(fs * size_s)
    t = np.arange(n) / fs
    env = np.exp(-6.91 * t / size_s)                      # -60 dB po size_s
    ir = rng.standard_normal((n, 2)) * env[:, None]
    # tłumienie wysokich: im później, tym ciemniej (dwa pasma)
    lo = signal.sosfilt(signal.butter(2, damp_hz, "lowpass", fs=fs, output="sos"), ir, axis=0)
    hi = ir - lo
    hi *= np.exp(-6.91 * t / (size_s * 0.35))[:, None]
    ir = lo + hi
    # wczesne odbicia
    for k, (ms, g) in enumerate([(7, 0.5), (13, 0.4), (19, 0.33), (29, 0.25), (37, 0.2)]):
        i = int(fs * ms / 1000)
        ir[i, k % 2] += g * 3
    pre = np.zeros((int(fs * predelay_ms / 1000), 2))
    ir = np.vstack([pre, ir])
    return ir / np.sqrt((ir ** 2).sum() / 2)


def _delay(x, fs, time_ms, feedback, pingpong, repeats=6):
    d = int(fs * time_ms / 1000)
    src = signal.sosfilt(signal.butter(2, [250, 6000], "bandpass", fs=fs, output="sos"), x.mean(axis=1))
    out = np.zeros((len(x) + d * (repeats + 1), 2))
    g = 1.0
    reps = 1 if feedback <= 0 else repeats
    lp = signal.butter(1, 4500, "lowpass", fs=fs, output="sos")
    s = src
    for k in range(1, reps + 1):
        ch = (k % 2) if pingpong else None
        a = k * d
        if ch is None:
            out[a:a + len(s)] += (g * s)[:, None] * 0.7071
        else:
            out[a:a + len(s), ch] += g * s
        g *= feedback if feedback > 0 else 0
        s = signal.sosfilt(lp, s)
        if g < 0.02:
            break
    return out[:len(x)]


def render_wet(dry, fs, p, name=""):
    """Ścieżka efektu (pogłos + echo), znormalizowana do głośności suchej ścieżki."""
    if not p.reverb and not p.delay:
        return np.zeros_like(dry)
    send = signal.sosfilt(signal.butter(2, [180, 9000], "bandpass", fs=fs, output="sos"),
                          np.asarray(dry, dtype=np.float32), axis=0).astype(np.float32)
    wet = np.zeros((len(dry), 2), dtype=np.float32)
    if p.reverb:
        L.log(f"{name}: pogłos {p.reverb['size_s']:g} s, predelay {p.reverb['predelay_ms']:g} ms", tag="fx")
        ir = _reverb_ir(fs, p.reverb["size_s"], p.reverb["predelay_ms"], p.reverb["damp_hz"])
        m = send.mean(axis=1)
        ir = ir.astype(np.float32)
        for c in range(2):
            wet[:, c] += p.reverb["mix"] * signal.oaconvolve(m, ir[:, c])[:len(dry)].astype(np.float32)
    if p.delay:
        L.log(f"{name}: echo {p.delay['time_ms']:g} ms, feedback {p.delay['feedback']:.2f}"
              f"{', ping-pong' if p.delay['pingpong'] else ''}", tag="fx")
        wet += p.delay["mix"] * _delay(send, fs, p.delay["time_ms"], p.delay["feedback"], p.delay["pingpong"])
    l_wet = dsp.integrated_lufs(wet, fs)
    if l_wet > -69:
        wet *= dsp.undb(DRY_LUFS - 6.0 - l_wet)   # 100% efektu = 6 dB ciszej niż wokal
    return wet.astype(np.float32)


def process_dry(x, fs, p, name="", smart=True):
    if p.key == "sample":                                  # bez obróbki: tylko poziom jak pozostałe ścieżki
        x = x.astype(np.float32)
        lv = dsp.integrated_lufs(x, fs)
        L.log(f"{name}: sample bez obróbki ({lv:.1f} LUFS)", tag="vocal")
        return (x * dsp.undb(DRY_LUFS - lv)).astype(np.float32) if lv > -69 else x
    bmask = None
    if smart and p.key not in SM.SKIP:
        a = SM.analyze_vocal(x, fs)
        L.log(f"{name}: smart – {SM.summary(a)}", tag="smart")
        x = SM.repair(x, fs, a, name)
        x, _nb, bmask = SM.breaths(x, fs, name)
        p, notes = SM.adapt(p, a)
        L.log(f"{name}: smart – {', '.join(notes) if notes else 'no corrections needed'}", tag="smart")
    x = dsp.apply_sos(x.astype(np.float32), [dsp.highpass(fs, p.hp, 2)])
    if p.tune > 0:
        x, voiced = autotune(x, fs, p.tune)
        L.log(f"{name}: auto-tune – dźwięczne {voiced:.0%} ramek ściągnięte do półtonów", tag="vocal")
    x = dsp.apply_sos(x, dsp.eq_chain(fs, p.eq))
    eq = ", ".join(f"{f:g} Hz {g:+.1f}" for _k, f, g, _q in p.eq)
    L.log(f"{name}: filtr {p.hp:g} Hz, EQ [{eq}]", tag="vocal")
    l0 = dsp.integrated_lufs(x, fs)
    if l0 > -69:
        x = (x * dsp.undb(WORK_LUFS - l0)).astype(np.float32)
    x = deesser(x, fs, p.deess, f0=p.deess_f0)
    x, gr = dsp.compressor(x, fs, p.comp_thr, p.comp_ratio, p.attack_ms, p.release_ms, knee_db=6.0)
    L.log(f"{name}: de-esser, kompresja {p.comp_ratio:g}:1 (redukcja do {gr:.1f} dB)", tag="vocal")
    x = deesser(x, fs, p.deess + 2.0, f0=p.deess_f0)        # drugi, lżejszy przebieg po kompresji
    x = dsp.saturate(x, p.saturation)
    if bmask is not None:
        x = SM.breaths_post(x, bmask)
    l1 = dsp.integrated_lufs(x, fs)
    if l1 > -69:
        x = (x * dsp.undb(DRY_LUFS - l1)).astype(np.float32)
    if smart and p.key not in SM.SKIP:
        x = SM.safety(x, fs, name)
    return x


def load_vocal(path, fs_target=None):
    from .common import load
    x, fs = load(path)
    x = x[:, :2]
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)            # mono -> środek panoramy
    if fs_target and fs != fs_target:
        g = math.gcd(fs, fs_target)
        x = signal.resample_poly(x, fs_target // g, fs // g, axis=0).astype(np.float32)
        fs = fs_target
    return x, fs


def render_track(path, preset_key, fs_target, manual=None, smart=True):
    """Renderuje (z cache) suchą i mokrą wersję ścieżki. Zwraca (dry.wav, wet.wav, sekundy).
    preset_key == 'manual' -> ustawienia z suwaków (słownik `manual`, wchodzi do klucza cache)."""
    extra = json.dumps({**MANUAL_DEFAULT, **(manual or {})}, sort_keys=True) if preset_key == "manual" else ""
    smart_tag = "" if preset_key in SM.SKIP else (f"|smart{SM.VERSION}" if smart else "|nosmart")   # Manual/Sample: stary klucz
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|{preset_key}|{fs_target}|{extra}|v1{smart_tag}".encode()).hexdigest()[:16]
    d = os.path.join(CACHE, key)
    dry_p, wet_p = os.path.join(d, "dry.wav"), os.path.join(d, "wet.wav")
    name = os.path.basename(path)
    if os.path.exists(dry_p) and os.path.exists(wet_p):
        from .common import touch
        touch(d)
        L.log(f"{name}: {preset_key} z cache ({key})", tag="vocal")
        return dry_p, wet_p, sf.info(dry_p).duration
    t0 = time.time()
    L.log(f"{name}: start, opcja '{preset_key}', {fs_target} Hz", tag="vocal")
    os.makedirs(d, exist_ok=True)
    x, fs = load_vocal(path, fs_target)
    if preset_key == "raw":                   # no preset: decode / sample rate only – no analysis, no chain, no effect
        atomic_write(dry_p, x, fs, "FLOAT")
        atomic_write(wet_p, np.zeros((len(x), 2), np.float32), fs, "FLOAT")
        L.log(f"{name}: bez presetu – nagranie bez obróbki ({time.time() - t0:.1f} s)", "ok", tag="vocal")
        return dry_p, wet_p, len(x) / fs
    L.log(f"{name}: wczytano {len(x) / fs:.1f} s, {dsp.integrated_lufs(x, fs):.1f} LUFS, "
          f"szczyt próbki {dsp.db(float(np.abs(x).max()) + 1e-12):.1f} dBFS", tag="vocal")   # log only (cheap)
    p = get_preset(preset_key, manual)
    dry = process_dry(x, fs, p, name, smart=smart)
    wet = render_wet(dry, fs, p, name)
    atomic_write(dry_p, dry, fs, "FLOAT")
    atomic_write(wet_p, wet, fs, "FLOAT")
    L.log(f"{name}: gotowe w {time.time() - t0:.1f} s", "ok", tag="vocal")
    return dry_p, wet_p, len(dry) / fs


def render_preview(path, fs_target, manual, a, b, fx):
    """Podgląd ustawień ręcznych: fragment [a, b) s ścieżki, sucha + efekt (jak w mikserze) -> plik wav."""
    x, fs = load_vocal(path, fs_target)
    i0, i1 = int(max(0.0, a) * fs), int(min(len(x) / fs, b) * fs)
    x = x[i0:max(i0 + fs, i1)]
    p = get_preset("manual", manual)
    dry = process_dry(x, fs, p, "preview")
    wet = render_wet(dry, fs, p, "preview")
    n = min(len(dry), len(wet))
    y = (as2d_f32(dry[:n]) + as2d_f32(wet[:n]) * fx_gain(fx)).astype(np.float32)
    y = np.clip(y, -1.0, 1.0)
    out = os.path.join(CACHE, "manual_preview.wav")
    os.makedirs(CACHE, exist_ok=True)
    atomic_write(out, y, fs, "FLOAT")
    return out


BACKING_LUFS = -18.0    # podkład: ok. 2 dB głośniej niż przetworzony wokal (−20 LUFS) – suwak 0 dB = ten poziom


def _ensure_stereo(x):
    x = as2d_f32(x)
    return np.repeat(x, 2, axis=1) if x.shape[1] == 1 else x[:, :2]


def prepare_backing(path, fs_target):
    """Podkład (instrumental) do odsłuchu i opcjonalnie do miksu: stereo, częstotliwość wokali,
    poziom BACKING_LUFS – bez żadnej innej obróbki. Zwraca (plik.wav, sekundy)."""
    from .common import load, to_rate
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|{fs_target}|{BACKING_LUFS}|backing-v1".encode()).hexdigest()[:16]
    d = os.path.join(CACHE, key)
    out = os.path.join(d, "backing.wav")
    if os.path.exists(out):
        L.log(f"podkład {os.path.basename(path)} z cache", tag="vocal")
        return out, sf.info(out).duration
    os.makedirs(d, exist_ok=True)
    try:
        x, fs = load(path)
    except Exception:  # noqa: BLE001  (MP3 / MP4 – przez ffmpeg)
        from .export import decode_native
        x, fs = decode_native(path)
    x = _ensure_stereo(to_rate(x, fs, fs_target))
    lufs = dsp.integrated_lufs(x, fs_target)
    g = BACKING_LUFS - lufs if lufs > -70 else 0.0
    x = (x * dsp.undb(g)).astype(np.float32)
    atomic_write(out, x, fs_target, "FLOAT")
    L.log(f"podkład {os.path.basename(path)}: {len(x) / fs_target:.1f} s, {lufs:.1f} LUFS -> {BACKING_LUFS:.0f} LUFS "
          f"({g:+.1f} dB)", "ok", tag="vocal")
    return out, len(x) / fs_target


def prepare_backing_edit(raw, ops, offset_ms):
    """Podkład po edycjach z osi czasu (wyciszenia) i przesunięciu -> (plik, fala, sekundy)."""
    ed = raw
    if ops:
        key = hashlib.sha1(json.dumps([raw, os.path.getmtime(raw), ops]).encode()).hexdigest()[:16]
        ed = os.path.join(os.path.dirname(raw), f"bkedit_{key}.wav")
        if not os.path.exists(ed):
            x, fs = _edit_one(raw, ops, {}, 0)
            atomic_write(ed, x, fs, "FLOAT")
            L.log(f"podkład: edycje na osi czasu ({len(ops)})", tag="vocal")
    pk, dur = peaks(ed)
    return shift_file(ed, offset_ms), pk, dur


def shift_file(path, offset_ms):
    """Kopia pliku przesunięta w czasie: offset > 0 – cisza na początku (ścieżka później),
    offset < 0 – ucięty początek (ścieżka wcześniej). 0 -> ten sam plik."""
    if not path or abs(offset_ms) < 0.5:
        return path
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}|{offset_ms:.1f}|shift-v1".encode()).hexdigest()[:16]
    out = os.path.join(os.path.dirname(path), f"shift_{key}.wav")
    if os.path.exists(out):
        from .common import touch
        touch(out)
        return out
    x, fs = sf.read(path, dtype="float32", always_2d=True)
    n = int(round(abs(offset_ms) / 1000 * fs))
    if offset_ms > 0:
        y = np.concatenate([np.zeros((n, x.shape[1]), np.float32), x])
    else:
        y = x[min(n, len(x) - 1):]
    atomic_write(out, y, fs, "FLOAT")
    return out


def shift_pair(dry, wet, offset_ms, name=""):
    r = shift_file(dry, offset_ms), shift_file(wet, offset_ms)
    L.log(f"{name}: przesunięcie {offset_ms:+.0f} ms", tag="vocal")
    return r


def merge(tracks, out_path, fs, fmt="wav24", limit=True):
    """tracks: lista dict(dry, wet, volume_db, fx) – wet może być None (podkład). Sumuje dokładnie tak jak
    odsłuch na żywo, potem zabezpiecza szczyty (limiter true-peak -1 dBTP tylko gdy potrzeba). WAV 24 bit."""
    parts = []
    for t in tracks:
        dry, _ = sf.read(t["dry"], dtype="float32", always_2d=True)
        v = dsp.undb(t["volume_db"])
        if t.get("wet"):
            wet, _ = sf.read(t["wet"], dtype="float32", always_2d=True)
            n = max(len(dry), len(wet))
            p = np.zeros((n, 2), np.float32)
            p[:len(dry)] += _ensure_stereo(dry) * v
            p[:len(wet)] += _ensure_stereo(wet) * (v * fx_gain(t["fx"]))
            parts.append(p)
        else:
            parts.append(_ensure_stereo(dry) * v)
    n = max(len(p) for p in parts)
    mix = np.zeros((n, 2), dtype=np.float32)
    for p in parts:
        mix[:len(p)] += p
    tp_before = dsp.true_peak_db(mix)
    L.log(f"scalanie: {count(len(tracks), 'stem', 'pl')}, suma {n / fs:.1f} s, szczyt {tp_before:+.2f} dBTP", tag="merge")
    lim = 0.0
    if limit and tp_before > CEILING_DBTP:
        mix, lim = dsp.limiter(mix, fs, CEILING_DBTP - 0.05, lookahead_ms=1.5, release_ms=60)
        L.log(f"limiter true-peak: redukcja {lim:.2f} dB -> {CEILING_DBTP} dBTP", "warn", tag="merge")
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    _write_mix(mix, fs, out_path, fmt)
    return dict(path=out_path, lufs=dsp.integrated_lufs(mix, fs), true_peak=dsp.true_peak_db(mix),
                limited_db=lim, peak_before=tp_before, seconds=n / fs)


MERGE_FORMATS = ["wav24", "wav16", "mp3_320", "mp3_256", "mp3_192"]


def _write_mix(mix, fs, out_path, fmt):
    """WAV 24 bit / WAV 16 bit (44,1 kHz z ditherem) / MP3 (kodowanie, kontrola szczytów po dekodowaniu)."""
    from .common import safety_limit, to_rate
    from . import export as E
    if fmt == "wav24":
        sf.write(out_path, mix, fs, subtype="PCM_24")
    elif fmt == "float":                      # 0.29: mix handed to ALBUM – 32-bit float, nothing limited or clipped
        sf.write(out_path, mix, fs, subtype="FLOAT")
    elif fmt == "wav16":
        y = safety_limit(to_rate(mix, fs, 44100), 44100, CEILING_DBTP)
        sf.write(out_path, E.tpdf_16(y), 44100, subtype="PCM_16")
    else:
        import subprocess
        import tempfile
        rate = fmt.split("_")[1]
        y = safety_limit(to_rate(mix, fs, 44100), 44100, CEILING_DBTP)
        trim = 0.0
        with tempfile.TemporaryDirectory(prefix="pma-") as tmp:
            for _ in range(4):
                wav = os.path.join(tmp, "mix.wav")
                sf.write(wav, (y * dsp.undb(trim)).astype(np.float32), 44100, subtype="FLOAT")
                subprocess.run([E.FFMPEG, "-v", "error", "-y", "-i", wav, "-c:a", "libmp3lame", "-b:a", rate + "k",
                                "-id3v2_version", "3", out_path], check=True, capture_output=True)
                tp = dsp.true_peak_db(E._decode(out_path))
                if tp <= CEILING_DBTP:
                    break
                trim -= tp - CEILING_DBTP + 0.1
    L.log(f"zapisano {os.path.basename(out_path)} ({fmt}, {fs} Hz)", "ok", tag="merge")


# ------------------------------------------------------------------ edycja na osi czasu
def _edit_one(path, ops, sources, which, fs_hint=None):
    """ops: lista ('silence', a, b) albo ('paste', src_path, a, b, dest) w sekundach czasu ścieżki (bez offsetu).
    sources: {src_path: (dry, wet)} – przetworzone pliki ścieżek, z których kopiujemy."""
    x, fs = sf.read(path, dtype="float32", always_2d=True)
    x = x.copy()
    fade = max(1, int(0.005 * fs))                      # 5 ms – bez trzasków na brzegach

    def ramp(n, up):
        r = np.linspace(0, 1, n, dtype=np.float32) if up else np.linspace(1, 0, n, dtype=np.float32)
        return r[:, None]
    prot = []                                           # samples written by earlier fx ops (clean must not mute them)
    for op in ops:
        if op[0] == "silence":
            a, b = int(op[1] * fs), int(op[2] * fs)
            a, b = max(0, a), min(len(x), b)
            if b <= a:
                continue
            f = min(fade, (b - a) // 2)
            x[a:b] = 0
            if f and a - f >= 0:
                x[a - f:a] *= ramp(f, False)
            if f and b + f <= len(x):
                x[b:b + f] *= ramp(f, True)
        elif op[0] == "paste":
            src = sources.get(op[1])
            if not src:
                continue
            y, _ = sf.read(src[which], dtype="float32", always_2d=True)
            a, b, d = int(op[2] * fs), int(op[3] * fs), int(op[4] * fs)
            seg = y[max(0, a):min(len(y), b)].copy()
            if not len(seg) or d < 0:
                continue
            f = min(fade, len(seg) // 2)
            if f:
                seg[:f] *= ramp(f, True)
                seg[-f:] *= ramp(f, False)
            if d + len(seg) > len(x):
                x = np.concatenate([x, np.zeros((d + len(seg) - len(x), x.shape[1]), np.float32)])
            if seg.shape[1] != x.shape[1]:
                seg = np.repeat(seg[:, :1], x.shape[1], axis=1)
            x[d:d + len(seg)] = seg                      # wklejenie zastępuje to, co było w tym miejscu
        elif op[0] == "trim":                             # ("trim", od, do): klip przycięty za krawędzie
            a, b = max(0, int(op[1] * fs)), min(len(x), int(op[2] * fs))
            f = fade
            if a > 0:
                x[:a] = 0
                n = min(f, len(x) - a)
                if n > 0:
                    x[a:a + n] *= ramp(n, True)
            if b < len(x):
                x[b:] = 0
                if b - f >= 0:
                    x[b - f:b] *= ramp(f, False)
        elif op[0] == "clean":                            # Smart Cleanup: ("clean", head, tail, [[a, b], ...])
            from .cleanup import apply_clean
            apply_clean(x, fs, op, wet=which == 1, protect=prot)
        elif op[0] == "fx":                               # 1.2.0 vocal effect: ("fx", a, b, kind, params, id)
            from . import vfx
            prot.append(vfx.protect_range(op, fs, len(x)))
            x = vfx.apply(x, fs, op, wet=which == 1)
        elif op[0] == "scratch":                          # ("scratch", od, do, bpm, styl, uderzenia[, próbka])
            from .scratch import render_scratch
            a, b = max(0, int(op[1] * fs)), min(len(x), int(op[2] * fs))
            bpm, style, beats = float(op[3]), op[4], int(op[5])
            whole = len(op) > 6 and op[6] == "all"
            beat_n = int(60.0 / bpm * fs)
            region = min(beats * beat_n, b - a)           # skrecz tylko w zaznaczeniu – dalej wokal zostaje
            if region < int(0.05 * fs):
                continue
            smp = x[a:b].copy() if whole else x[a:min(b, a + beat_n)].copy()
            n_beats = max(1, int(np.ceil(region / beat_n)))
            sc = render_scratch(smp, fs, bpm, style, n_beats, seed=int(op[1] * 1000) % 9973,
                                max_range=(len(smp) / fs) if whole else None)[:region]
            if sc.shape[1] != x.shape[1]:
                sc = np.repeat(sc[:, :1], x.shape[1], axis=1)
            orig = x[a:a + region].copy()
            fi = min(int(0.010 * fs), region // 4)          # łagodne wejście
            fo = min(int(0.060 * fs), region // 3)          # przejście skrecz -> oryginalny wokal (stała moc)
            if fi:
                r = np.linspace(0, 1, fi, dtype=np.float32)[:, None]
                sc[:fi] = sc[:fi] * r + orig[:fi] * (1 - r)
            if fo:
                th = np.linspace(0, np.pi / 2, fo, dtype=np.float32)[:, None]
                sc[-fo:] = sc[-fo:] * np.cos(th) + orig[-fo:] * np.sin(th)
            x[a:a + region] = sc
    return x, fs


def prepare_track(dry, wet, ops, sources, offset_ms, name=""):
    """Gotowe pliki dla miksera: przetworzona ścieżka -> edycje z osi czasu -> przesunięcie.
    Zwraca dict(dry, wet, peaks, duration) – fala liczona po edycji, przed przesunięciem."""
    ed_dry, ed_wet = dry, wet
    # 1.2.0 perf: only the tracks this one really pastes from belong to its key – before, every track rendered
    # at that moment was in it, so the same edits were recomputed (and stored again) after any other track changed
    # or when tracks finished in another order (reopen).
    used = {op[1] for op in ops if op and op[0] == "paste"}
    sources = {k: v for k, v in sources.items() if k in used}
    if ops:
        kparts = [dry, wet, ops, {k: list(v) for k, v in sorted(sources.items())},
                  [os.path.getmtime(p) for v in sources.values() for p in v]]
        if any(op[0] == "fx" for op in ops):              # effect engine version only when effects are used
            from . import vfx                             # (projects without effects keep their old cache keys)
            kparts.append(f"vfx{vfx.VERSION}")
        key = hashlib.sha1(json.dumps(kparts, default=str).encode()).hexdigest()[:16]
        d = os.path.dirname(dry)
        ed_dry, ed_wet = os.path.join(d, f"edit_{key}_dry.wav"), os.path.join(d, f"edit_{key}_wet.wav")
        if os.path.exists(ed_dry) and os.path.exists(ed_wet):
            from .common import touch
            touch(ed_dry)                                 # used now -> not pruned as stale
            touch(ed_wet)
        else:
            for src, out, which in ((dry, ed_dry, 0), (wet, ed_wet, 1)):
                x, fs = _edit_one(src, ops, sources, which)
                atomic_write(out, x, fs, "FLOAT")
            L.log(f"{name}: edycje na osi czasu ({len(ops)})", tag="vocal")
    pk, dur = peaks(ed_dry)
    a, b = shift_pair(ed_dry, ed_wet, offset_ms, name) if abs(offset_ms) >= 0.5 else (ed_dry, ed_wet)
    return dict(dry=a, wet=b, peaks=pk, duration=dur)


PEAK_HOP_S = 0.01      # jeden punkt fali na 10 ms – wystarcza też przy dużym przybliżeniu osi czasu


def peaks(path):
    """Obwiednia do rysowania fali na osi czasu: maksimum |x| (kanały złączone) co PEAK_HOP_S – w prawdziwej skali
    (1.0 = 0 dBFS), żeby wysokość fali pokazywała rzeczywisty poziom ścieżki."""
    x, fs = sf.read(path, dtype="float32", always_2d=True)
    m = np.abs(x).max(axis=1)
    hop = max(1, int(fs * PEAK_HOP_S))
    n = int(np.ceil(len(m) / hop))
    m = np.pad(m, (0, n * hop - len(m)))
    p = m.reshape(n, hop).max(axis=1)
    return np.minimum(p, 4.0).astype(np.float16), len(x) / fs


def render_fx_preview(raw_dry, raw_wet, ops, sources, op, fx):
    """1.2.0 effect preview: the track's edits incl. the edited / new effect `op`, around the effect (swell / tail
    included, ≤ 4 s each side), mixed like the mixer (dry + wet × FX). Only cache files are written.
    1.2.1 (speed, same result): when `op` is the last edit (a new effect, or the last one edited) the track with all
    the other edits is exactly the file the mixer already plays (prepare_track cache hit) – only `op` is applied,
    on its own region. Otherwise (an effect in the middle of the list, or a whole-vocal effect) the whole track."""
    from . import vfx
    sources = {k: v for k, v in sources.items() if any(o and o[0] == "paste" and o[1] == k for o in ops)}
    last = bool(ops) and ops[-1] is op or (bool(ops) and list(ops[-1]) == list(op))
    if last and op[2] is not None:
        if len(ops) > 1:
            r = prepare_track(raw_dry, raw_wet, [list(o) for o in ops[:-1]], sources, 0.0, "preview")
            bd, bw = r["dry"], r["wet"]
        else:
            bd, bw = raw_dry, raw_wet
        info = sf.info(bd)
        fs, n0 = info.samplerate, info.frames
        st, en = vfx.extent(op, fs, n0)
        i0, i1 = vfx._range(op, fs, n0)
        a = max(0, min(st, i0) - int(0.5 * fs), i0 - int(4 * fs))
        b = min(max(en, n0), max(en, i1) + int(0.3 * fs), i1 + int(4 * fs))
        d = a / fs
        sop = [op[0], op[1] - d, op[2] - d] + list(op[3:])            # the op in slice time
        dry, _ = sf.read(bd, dtype="float32", always_2d=True, start=a, stop=min(n0, b))
        wet, _ = sf.read(bw, dtype="float32", always_2d=True, start=a, stop=min(n0, b))
        dry = vfx.apply(dry.copy(), fs, sop)
        wet = vfx.apply(wet.copy(), fs, sop, wet=True)
        lo, hi = 0, b - a
    else:
        r = prepare_track(raw_dry, raw_wet, ops, sources, 0.0, "preview")
        dry, fs = sf.read(r["dry"], dtype="float32", always_2d=True)
        wet, _ = sf.read(r["wet"], dtype="float32", always_2d=True)
        n0 = sf.info(raw_dry).frames
        st, en = vfx.extent(op, fs, n0)
        i0, i1 = vfx._range(op, fs, n0)
        if op[2] is None:                                 # whole vocal: 12 s from the first sung part
            loud = np.flatnonzero(np.abs(dry).max(axis=1) > 10 ** (-40 / 20))
            lo = max(0, (int(loud[0]) if len(loud) else 0) - int(0.3 * fs))
            hi = lo + int(12 * fs)
        else:
            lo = max(0, min(st, i0) - int(0.5 * fs), i0 - int(4 * fs))
            hi = min(len(dry), max(en, i1) + int(0.3 * fs), i1 + int(4 * fs))
    n = min(len(dry), len(wet), hi)
    y = _ensure_stereo(dry[lo:n]) + _ensure_stereo(wet[lo:n]) * fx_gain(fx)
    y = np.clip(y, -1.0, 1.0).astype(np.float32)
    out = os.path.join(CACHE, "vfx_preview.wav")
    os.makedirs(CACHE, exist_ok=True)
    atomic_write(out, y, fs, "FLOAT")
    return out
