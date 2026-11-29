"""What is this material? Several independent measurements vote; low agreement = low confidence = caution.

Roles (exactly one): vocal, beat (instrumental), full_mix (mixed song, not mastered), master (finished song).
Flags (any): quiet, clipped, dynamic, mono, stereo, album (set by the caller when the file is part of an album).
Evidence only from existing analyzers: batch.classify (pitch / voicing), refmatch core profile (loudness,
crest, density, width, corr, tone zones), doctor.analyze (clipping, mono, true peak).
"""
from dataclasses import dataclass, field

ROLES = ("vocal", "beat", "full_mix", "master")
CAUTION = 0.55           # below this confidence SMART only fixes defects (no tonal / dynamic changes)


@dataclass
class Material:
    role: str
    confidence: float
    flags: list = field(default_factory=list)
    scores: dict = field(default_factory=dict)       # role -> vote share (0..1)
    evidence: dict = field(default_factory=dict)

    @property
    def cautious(self):
        return self.confidence < CAUTION

    def to_dict(self):
        return dict(role=self.role, confidence=self.confidence, flags=list(self.flags), scores=dict(self.scores),
                    evidence=dict(self.evidence), cautious=self.cautious)


def _vote(scores, role, w):
    scores[role] = scores.get(role, 0.0) + w


def classify(core, doc, voice, album=False):
    """core: refmatch profile, doc: doctor.analyze measurements, voice: (kind, details) from batch.classify."""
    kind, det = voice
    s = {r: 0.0 for r in ROLES}
    voiced, width = det.get("voiced", 0.0), det.get("width", -99.0)
    lufs, crest = core.get("lufs", -70.0), core.get("crest", 12.0)
    z = core.get("zones") or {}
    bass, mid = z.get("bass", -60.0), z.get("mid", -60.0)
    sub = z.get("sub", -60.0)
    low = max(sub, bass) - mid                      # vocal takes: ≤ −20, music with a low end: ≥ 0
    sung = kind in ("singing", "speech")
    # 1. low end: the strongest single cue (an isolated voice has almost nothing below 160 Hz)
    if low < -15:
        _vote(s, "vocal", 2.0)
    elif low < -5:
        _vote(s, "vocal", 0.8)
        for r in ("beat", "full_mix", "master"):
            _vote(s, r, 0.4)
    else:
        for r in ("beat", "full_mix", "master"):
            _vote(s, r, 1.0)
    # 2. pitch tracker: a voice is present (take or song) or not (beat)
    if sung:
        _vote(s, "vocal", 1.5 * min(1.0, voiced / 0.6) if low < -5 else 0.3)
        _vote(s, "full_mix", 0.6)
        _vote(s, "master", 0.6)
    elif voiced >= 0.45:                            # a melody line inside music (song with vocals)
        _vote(s, "full_mix", 0.9)
        _vote(s, "master", 0.9)
    else:
        _vote(s, "beat", 1.4)
    # 3. stereo image: a mono file or very narrow image fits a vocal take; wide fits music
    if doc.get("mono_file") or width < -30:
        _vote(s, "vocal", 0.5)
    elif width > -25:
        for r in ("beat", "full_mix", "master"):
            _vote(s, r, 0.3)
    # 4. loudness + density: finished masters are loud and dense, mixes keep headroom
    tp = core.get("tp", doc.get("tp", -10.0))
    if (lufs > -13.0 and crest < 11.0) or (lufs > -17.0 and tp > -1.5):      # loud / peaks at full scale
        _vote(s, "master", 1.4)
        _vote(s, "full_mix", -0.4)
    elif lufs < -16 or crest > 13:
        _vote(s, "full_mix", 0.7)
        _vote(s, "beat", 0.3)
    else:
        _vote(s, "master", 0.4)
        _vote(s, "full_mix", 0.4)
    s = {r: max(0.0, v) for r, v in s.items()}
    tot = sum(s.values()) or 1.0
    shares = {r: round(v / tot, 3) for r, v in s.items()}
    order = sorted(shares, key=shares.get, reverse=True)
    role, second = order[0], order[1]
    margin = shares[role] - shares[second]
    conf = float(min(1.0, 0.35 + 1.6 * margin)) * float(min(1.0, 0.5 + core.get("confidence", 0.5)))
    if core.get("seconds", 0) < 10:
        conf *= 0.7                                   # short excerpts are hard to judge
    flags = ["mono" if doc.get("mono_file") or core.get("mono") else "stereo"]
    if lufs < -30:
        flags.append("quiet")
    if doc.get("clip_runs", 0) >= 3 and doc.get("clips_per_min", 0) >= 1:
        flags.append("clipped")
    if core.get("lra", 0) > 12 or crest > 16:
        flags.append("dynamic")
    if album:
        flags.append("album")
    ev = dict(voice=kind, voiced=voiced, width=width, lufs=round(lufs, 1), crest=round(crest, 1),
              low_vs_mid=round(low, 1), lra=round(core.get("lra", 0.0), 1), second=second)
    return Material(role=role, confidence=round(conf, 3), flags=flags, scores=shares, evidence=ev)
