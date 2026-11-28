"""Live DJ engine: two vinyl decks + mixer with a scratch crossfader, rendered block by block in real time.

Deck model: needle position `pos` (frames). Motor turns the record at `pitch` (1.0 = normal speed).
While the hand touches the platter, position follows the hand (with a little inertia), so speed and
direction come from the hand – pitch goes up/down by itself, slow movement is quieter and darker, like vinyl.
After release the platter spins back up to motor speed (or stays stopped when the deck is paused).
Audio goes out through GStreamer appsrc with small buffers (~10 ms)."""
import threading

import numpy as np
from scipy.signal import lfilter

FS = 48000
BLOCK = 256                    # ~5.3 ms per block
REV_S = 1.8                    # one platter turn at 33⅓ rpm = 1.8 s of audio


class Deck:
    def __init__(self):
        self.x = np.zeros((FS, 2), np.float32)
        self.name = ""
        self.pos = 0.0
        self.rate = 0.0                     # current platter speed (frames per frame)
        self.playing = False
        self.pitch = 1.0
        self.gain = 1.0
        self.loop = False
        self.cue = 0.0
        self.touch = False
        self.hand = 0.0                     # hand target position (frames) while touching
        self._lp = np.zeros(2, np.float32)  # low-pass state (vinyl darkness / anti-alias)

    def load(self, x, name):
        x = np.asarray(x, np.float32)
        if x.ndim == 1:
            x = x[:, None]
        if x.shape[1] == 1:
            x = np.repeat(x, 2, axis=1)
        self.x, self.name = x[:, :2].copy(), name
        self.pos = self.cue = 0.0
        self.rate = 0.0

    @property
    def length(self):
        return len(self.x)

    def seconds(self):
        return self.pos / FS

    def grab(self):
        self.hand, self.touch = self.pos, True

    def move(self, d_seconds):
        self.hand += d_seconds * FS

    def release(self):
        self.touch = False

    def render(self, n):
        target = self.pitch if self.playing else 0.0
        if self.touch:
            new = self.pos + (self.hand - self.pos) * 0.45          # hand + platter inertia
            p = np.linspace(self.pos, new, n, endpoint=False)
            self.rate = (new - self.pos) / n
            self.pos = new
        else:
            r0 = self.rate
            r1 = r0 + (target - r0) * (0.12 if self.playing else 0.06)   # spin-up / brake
            rates = np.linspace(r0, r1, n)
            p = self.pos + np.concatenate(([0.0], np.cumsum(rates[:-1])))
            self.rate = r1
            self.pos = p[-1] + rates[-1]
        L = self.length
        if self.loop and L > 1:
            p = np.mod(p, L - 1)
            wrapped = self.pos % (L - 1)
            self.hand += wrapped - self.pos
            self.pos = wrapped
        else:
            p = np.clip(p, 0, L - 1)
            self.pos = float(np.clip(self.pos, 0, L - 1))
            if self.touch:
                self.hand = float(np.clip(self.hand, 0, L - 1))
            if self.pos >= L - 1 and not self.touch:
                self.playing = False
        i = np.floor(p).astype(np.int64)
        f = (p - i)[:, None].astype(np.float32)
        j = np.minimum(i + 1, L - 1)
        y = self.x[i] * (1 - f) + self.x[j] * f
        v = abs(self.rate)
        # Slow = quieter and darker; fast = filtered (anti-alias). One-pole low-pass, cutoff follows speed.
        fc = 1800 + 9000 * min(v, 1.0) if v <= 1.0 else 11000 / max(1.0, v ** 0.6)
        a = float(1 - np.exp(-2 * np.pi * fc / FS))
        out, zi = lfilter([a], [1, a - 1], y, axis=0, zi=self._lp[None, :] * (1 - a))
        self._lp = (zi[0] / (1 - a)).astype(np.float32)
        vol = min(1.0, v / 0.9) ** 0.7
        return out * (vol * self.gain)


class DJEngine:
    def __init__(self):
        self.decks = [Deck(), Deck()]
        self.xfade = 0.5                    # 0 = only A, 1 = only B
        self.curve = "scratch"              # "scratch" = sharp cut, "mix" = smooth
        self.cut_b = False                  # momentary cut (crossfader click) for deck B
        self.master = 0.9
        self.lock = threading.Lock()
        self.recording = None               # list of blocks while recording
        self.level = 0.0
        self.pipe = None
        self.auto = AutoHand()

    # -------------------------------------------------------------- audio
    def _gains(self):
        x = self.xfade
        if self.curve == "scratch":         # open almost immediately from the edge (cut-in ~3%)
            ga = 1.0 if x < 0.97 else 0.0
            gb = 1.0 if x > 0.03 else 0.0
        else:
            ga, gb = np.cos(x * np.pi / 2), np.sin(x * np.pi / 2)
        if self.cut_b:
            gb = 0.0
        return ga, gb

    def mix_block(self, n=BLOCK):
        with self.lock:
            ga, gb = self._gains()
            a_deck, b_deck = self.decks
            if self.auto.on:
                g1 = self.auto.step(a_deck.pos / FS, b_deck)
                gate = np.linspace(self.auto.gate, g1, n)[:, None]       # ~5 ms fader ramp, no clicks
                self.auto.gate = g1
            else:
                gate = 1.0
            a = a_deck.render(n) * ga
            b = b_deck.render(n) * gb * gate
        y = np.tanh((a + b) * self.master)
        self.level = float(np.abs(y).max())
        if self.recording is not None:
            self.recording.append(y.copy())
        return y.astype(np.float32)

    def start(self, sink=None):
        if self.pipe:
            return
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        sink = sink or "autoaudiosink"
        desc = (f"appsrc name=src is-live=true format=time do-timestamp=false block=true max-bytes={BLOCK * 8 * 4} "
                f"caps=audio/x-raw,format=F32LE,rate={FS},channels=2,layout=interleaved ! "
                f"queue max-size-buffers=4 ! audioconvert ! audioresample ! {sink}")
        self.pipe = Gst.parse_launch(desc)
        src = self.pipe.get_by_name("src")
        self._t = 0
        self._run = True

        def feed():
            while self._run:
                y = self.mix_block()
                buf = Gst.Buffer.new_wrapped(y.tobytes())
                buf.pts = self._t * Gst.SECOND // FS
                buf.duration = BLOCK * Gst.SECOND // FS
                self._t += BLOCK
                if src.emit("push-buffer", buf) != Gst.FlowReturn.OK:
                    break
        self.pipe.set_state(Gst.State.PLAYING)
        self._th = threading.Thread(target=feed, daemon=True)
        self._th.start()

    def stop(self):
        self._run = False
        if self.pipe:
            from gi.repository import Gst
            self.pipe.set_state(Gst.State.NULL)
            self.pipe = None

    # -------------------------------------------------------------- recording
    def rec_start(self):
        self.recording = []

    def rec_stop(self):
        r, self.recording = self.recording, None
        return np.concatenate(r) if r else None


# ------------------------------------------------------------------ automatic scratching (a virtual DJ hand)
# Techniques on a 16-step bar (step = 1/16 note): (start step, length in steps, move) – moves from scratch._move.
TECH = {
    "baby": [(0, 2, "baby"), (2, 2, "baby"), (4, 4, "baby"), (8, 2, "baby"), (10, 2, "baby"), (12, 4, "baby")],
    "chirp": [(0, 1, "chirp"), (2, 1, "chirp"), (3, 1, "chirp"), (6, 2, "chirp"), (8, 1, "chirp"),
              (10, 1, "chirp"), (11, 1, "chirp"), (14, 2, "chirp")],
    "transformer": [(0, 8, "transform"), (8, 8, "transform_back")],
    "tear": [(0, 4, "tear"), (4, 4, "tear"), (8, 4, "tear"), (12, 2, "baby"), (14, 2, "baby")],
    "flare": [(0, 4, "flare"), (4, 4, "flare"), (8, 4, "flare"), (12, 4, "flare")],
    "scribble": [(0, 4, "fwd"), (4, 4, "back"), (8, 2, "baby"), (10, 2, "baby"), (12, 4, "scribble")],
    "drop": [(0, 3, "fwd")],                               # the sample "dropped" on the one, like a cut-in
}
# A real routine breathes: scratch bars answer the rap/beat, "None" = hand rewinds silently (fader closed).
ROUTINE = ["baby", None, "chirp", "flare", "tear", None, "transformer", "scribble",
           "drop", "chirp", "baby", "flare", None, "tear", "transformer", "chirp"]
AUTO_MODES = ["routine"] + list(TECH)


class AutoHand:
    """Drives deck B (hand on the record) and the crossfader in sync with deck A's beat grid.
    Human touch: every move has slightly different reach and timing (±5 ms), never machine-perfect."""

    def __init__(self):
        self.on = False
        self.mode = "routine"
        self.bpm = 90.0
        self.bar0 = 0.0                     # first downbeat in deck A's file (s)
        self.reach = 0.35                   # how far the hand pushes the record (s of audio)
        self.gate = 0.0
        self.now = ""
        self.seq = None                     # custom routine (e.g. an intro without rests)
        self._cache = {}

    def _shape(self, kind, ln):
        k = (kind, ln)
        if k not in self._cache:
            from .scratch import _move
            n = 64 * ln
            self._cache[k] = _move(kind, n, 64)
        return self._cache[k]

    def step(self, a_pos_s, deck_b):
        """Return target crossfader gate for deck B and set its hand; a_pos_s = deck A position."""
        beat = 60.0 / self.bpm
        steps = (a_pos_s - self.bar0) / beat * 4
        bar = int(np.floor(steps / 16))
        s = steps - bar * 16
        seq = self.seq or ROUTINE
        tech = seq[bar % len(seq)] if self.mode == "routine" else self.mode
        self.now = tech or ""
        p, g = 0.0, 0.0
        if tech:
            for k, (st, ln, kind) in enumerate(TECH[tech]):
                rng = np.random.default_rng(hash((bar, k)) & 0xFFFFFFFF)
                jit = rng.normal(0, 0.005) / beat * 4             # ±5 ms in steps
                u = (s - st - jit) / ln
                if 0 <= u < 1:
                    pp, gg = self._shape(kind, ln)
                    i = min(len(pp) - 1, int(u * len(pp)))
                    p = float(np.clip(pp[i] * (1 + 0.08 * rng.standard_normal()), 0, 1.2))
                    g = float(gg[i])
                    break
        # outside a move the hand drifts back to the cue (silent rewind), fader closed
        deck_b.touch = True
        target = deck_b.cue + p * self.reach * FS
        if g == 0.0 and p == 0.0:
            target = deck_b.hand + (deck_b.cue - deck_b.hand) * 0.2
        deck_b.hand = target
        return g


# ------------------------------------------------------------------ "scratch intro" rendered offline from a vocal track
INTRO = {1: ["baby"], 2: ["baby", "chirp"], 4: ["baby", "chirp", "tear", "flare"],
         8: ["baby", "chirp", "tear", "flare", "baby", "transformer", "chirp", "scribble"]}


def _first_word(x, fs):
    """Start of the first real vocal phrase: sustained loudness (≥ 0.8 s of the last 1 s above a level
    relative to the song's typical vocal loudness) – single clicks, breaths and quiet ad-libs are skipped."""
    hop = fs // 100
    m = np.abs(x).max(axis=1)
    n = len(m) // hop
    e = np.sqrt(np.mean(m[:n * hop].reshape(n, hop) ** 2, axis=1))
    if not n:
        return 0.0
    loud = np.percentile(e[e > 1e-5], 90) if np.any(e > 1e-5) else 1.0
    on = (e > 0.3 * loud).astype(float)
    win = 100                                              # 1 s
    dens = np.convolve(on, np.ones(win), mode="full")[win - 1:win - 1 + n]   # share of "on" in the NEXT 1 s
    hits = np.nonzero((on > 0) & (dens >= 0.6 * win))[0]
    if not len(hits):
        hits = np.nonzero(on)[0]
    return float(hits[0] * hop / fs) if len(hits) else 0.0


def _last_word(x, fs):
    """End of the last audible vocal inside x (s from x start), +60 ms of natural decay."""
    hop = fs // 100
    m = np.abs(x).max(axis=1)
    n = len(m) // hop
    if not n:
        return 0.0
    e = np.sqrt(np.mean(m[:n * hop].reshape(n, hop) ** 2, axis=1))
    loud = np.percentile(e[e > 1e-5], 90) if np.any(e > 1e-5) else 1.0
    hits = np.nonzero(e > 0.15 * loud)[0]
    return min(len(x) / fs, float((hits[-1] + 1) * hop / fs + 0.06)) if len(hits) else len(x) / fs


def intro_job(vocal_path, vocal_off, backing_path, backing_off, bars, mode, place, reach, out_dir, region=None, preview=False):
    """Render a DJ-style scratch of the vocal's first word, bar-synced to the backing track.
    place="before": the scratch fills the bars right before the vocal comes in (vocal untouched);
    place="replace": the scratch replaces the vocal's first bars, the rest of the vocal stays.
    Returns (wav path, timeline start s, vocal silence span in track time or None, bpm)."""
    import os
    import time
    from .common import load, atomic_write
    from .scratch import detect_grid
    from scipy.signal import resample_poly
    x, fs = load(vocal_path)
    if fs != FS:
        import math
        g = math.gcd(int(fs), FS)
        x = resample_poly(x, FS // g, int(fs) // g, axis=0).astype(np.float32)
    lo, hi = 0, len(x)                                   # search only inside the selection (timeline region)
    if region:
        lo = int(np.clip((region[0] - vocal_off) * FS, 0, len(x)))
        hi = int(np.clip((region[1] - vocal_off) * FS, lo, len(x)))
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    x = x[:, :2]
    onset = lo / FS + (_first_word(x[lo:hi], FS) if hi - lo > FS // 10 else 0.0)
    if backing_path:
        bpm, _b0, bar0 = detect_grid(backing_path, "rap")
        bar0 += backing_off
    else:
        bpm, bar0 = 90.0, 0.0
    bar_s = 240.0 / bpm
    t_word = vocal_off + onset                          # first word on the timeline
    k = np.floor((t_word - bar0) / bar_s + 0.25)        # bar the phrase belongs to (pickups up to ¼ bar early)
    line = bar0 + k * bar_s                             # bar line where the rapper comes in
    length = bars * bar_s
    end = None
    if place == "drop":                                  # fits the selection: ~½ scratch, 1 beat hand-off, vocal end
        beat_s = bar_s / 4
        start = bar0 + np.floor((t_word - bar0) / beat_s + 0.3) * beat_s   # never cut the word
        end = region[1] if region else start + 2 * bar_s
        v_end = vocal_off + lo / FS + _last_word(x[lo:hi], FS)     # where the phrase really ends
        end = min(end, max(v_end, t_word + 2 * beat_s))
        if end - start < 2 * beat_s:
            start = t_word
        sel = max(beat_s, end - start)
        scr_beats = max(1, int(round(sel * 0.5 / beat_s)))
        if scr_beats * beat_s > sel - beat_s:
            scr_beats = max(1, int((sel - beat_s) / beat_s))
        length = scr_beats * beat_s
    elif place == "before":
        start = line - length
        if start < 0:                                   # no room before the vocal -> replace instead
            place, start = "replace", line
    else:
        start = line
    eng = DJEngine()
    a, b = eng.decks
    a.load(np.zeros((int((length + bar_s) * FS), 2), np.float32), "")
    a.playing = True
    b.load(x, "")
    b.cue = b.pos = b.hand = onset * FS
    eng.auto.on, eng.auto.bpm, eng.auto.bar0, eng.auto.reach = True, bpm, 0.0, reach
    eng.auto.mode = mode
    eng.auto.seq = INTRO.get(bars, INTRO[4])
    eng.master = 1.0
    n = int(length * FS)
    y = np.concatenate([eng.mix_block() for _ in range(n // BLOCK + 1)])[:n]
    fade = min(n, int(0.01 * FS))
    y[-fade:] *= np.linspace(1, 0, fade)[:, None]
    pk = float(np.abs(y).max())
    if pk > 0:
        y *= min(3.0, float(np.abs(x).max()) / pk)
    if float(np.abs(y).max()) < 1e-4:
        raise RuntimeError("silent")
    silence = None
    if place == "drop":                                   # „tyky tyky” hand-off, then the end of the phrase
        sc = min(3.0, float(np.abs(x).max()) / pk) if pk > 0 else 1.0
        beat_s = bar_s / 4
        t_end = end - start - length                     # time left after the scratch
        T = min(beat_s, max(0.0, t_end * 0.5))
        eng.auto.mode, eng.auto.reach = "chirp", reach * 0.5      # light, quick chirps
        nT = int(T * FS)
        light = (np.concatenate([eng.mix_block() for _ in range(nT // BLOCK + 1)])[:nT] * sc) if nT else y[:0]
        e1 = int(np.clip((end - vocal_off) * FS, 0, len(x)))
        nt = max(0, int(round((t_end - T) * FS)))
        tail = x[max(0, e1 - nt):e1].astype(np.float32)
        lead = x[max(0, e1 - nt - nT):max(0, e1 - nt)].astype(np.float32)
        lead = np.pad(lead, ((nT - len(lead), 0), (0, 0)))
        if nT:
            r = np.linspace(0, 1, nT)[:, None]
            step = max(1, int(beat_s / 4 * FS))           # 1/16 gate on the vocal lead-in: ty-ky ty-ky
            g = (((np.arange(nT) // step) % 2) == 0).astype(np.float32)[:, None]
            g = np.maximum(g, r ** 2)                     # gate opens up towards the end
            trans = light * (1 - r) + lead * g * r
        else:
            trans = light
        xf = min(len(tail), int(0.01 * FS))
        if xf and len(trans) >= xf:
            tail[:xf] *= np.linspace(0, 1, xf)[:, None]
            trans[-xf:] *= np.linspace(1, 0.5, xf)[:, None]
        y = np.concatenate([y, trans, tail])
        silence = (float(max(0.0, start - vocal_off)), float(max(0.0, end - vocal_off)))
        n = len(y)
    os.makedirs(out_dir, exist_ok=True)
    if preview:                                          # scratch over the beat, then the vocal coming in (+2 bars)
        tail = int((1 if place == "drop" else 2) * bar_s * FS)
        mix = np.zeros((n + tail, 2), np.float32)
        mix[:n] += y
        v0 = int((start + length - vocal_off) * FS)
        if place != "drop":
            seg = x[max(0, v0):max(0, v0) + tail]
            mix[n:n + len(seg)] += seg
        if backing_path:
            bk, bfs = load(backing_path)
            if bfs != FS:
                import math
                g = math.gcd(int(bfs), FS)
                bk = resample_poly(bk, FS // g, int(bfs) // g, axis=0).astype(np.float32)
            if bk.shape[1] == 1:
                bk = np.repeat(bk, 2, axis=1)
            b0 = int((start - backing_off) * FS)
            bs = bk[max(0, b0):max(0, b0) + len(mix)]
            mix[:len(bs)] += bs[:, :2] * 0.8
        mix = np.tanh(mix)
        out = os.path.join(out_dir, "scratch-preview.wav")
        atomic_write(out, mix, FS, "FLOAT")
        return out, float(max(0.0, start)), None, float(bpm)
    out = os.path.join(out_dir, time.strftime("scratch-intro-%Y%m%d-%H%M%S.wav"))
    atomic_write(out, y.astype(np.float32), FS, "FLOAT")
    if place == "replace":
        silence = (float(max(0.0, start - vocal_off)), float(max(0.0, start + length - vocal_off)))
    return out, float(max(0.0, start)), silence, float(bpm)
