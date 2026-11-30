"""One result model for all SMART modules – plain dataclasses, JSON-safe, validated on load.

Life of a problem:
  detected      – measured, reported (may be harmless: severity below the action threshold)
  needs_action  – worth correcting; a Proposal says how
  corrected     – a processor applied it and the verifier accepted the result
  skipped       – deliberately not corrected (character lock, budget used, low confidence, user choice)
  unsafe        – cannot be corrected safely (e.g. squashed master, heavy clipping) – only reported
"""
import math
from dataclasses import asdict, dataclass, field

SCHEMA = 1
STATUSES = ("detected", "needs_action", "corrected", "skipped", "unsafe")
ZONES = ("sub", "bass", "lowmid", "mid", "presence", "air")      # the one tone model (album_smart.ZONES)
ORIGINS = ("user", "smart")
ACTIONS = ("eq", "hp", "dc", "polarity", "declip", "balance", "mono_below", "glue", "width", "gain", "repair", "clean", "none")


class SmartError(ValueError):
    """Invalid or incomplete SMART data (bad file in cache, wrong schema, impossible value)."""


def unit(v, name="value"):
    """0..1 float; NaN / None / garbage -> SmartError, out of range -> clamped."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise SmartError(f"{name}: not a number ({v!r})") from None
    if not math.isfinite(f):
        raise SmartError(f"{name}: not finite")
    return min(1.0, max(0.0, f))


def _num(v, name):
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise SmartError(f"{name}: not a number ({v!r})") from None
    if not math.isfinite(f):
        raise SmartError(f"{name}: not finite")
    return f


def _plain(v):
    """Evidence values: only JSON types (numpy scalars/arrays -> python), no audio-sized arrays."""
    if hasattr(v, "tolist"):
        v = v.tolist()
    if isinstance(v, (list, tuple)):
        if len(v) > 512:
            raise SmartError("evidence too large (audio data must not be stored in results)")
        return [_plain(i) for i in v]
    if isinstance(v, dict):
        return {str(k): _plain(i) for k, i in v.items()}
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


@dataclass
class Finding:
    key: str                         # e.g. "bass_heavy", "clip", "dc"
    source: str                      # module: doctor, album, refmatch, vocal, cleanup, repair, batch, export_qc
    severity: float = 0.0            # 0 harmless .. 1 serious
    confidence: float = 1.0          # 0 guess .. 1 certain
    status: str = "detected"
    zone: str = ""                   # tone zone when it is a tonal finding
    value: float = None              # measured value (dB, LU, ratio …)
    reason: str = ""                 # i18n key of the explanation
    evidence: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.key or not isinstance(self.key, str):
            raise SmartError("finding without key")
        if self.status not in STATUSES:
            raise SmartError(f"unknown status {self.status!r}")
        if self.zone and self.zone not in ZONES:
            raise SmartError(f"unknown zone {self.zone!r}")
        self.severity = unit(self.severity, "severity")
        self.confidence = unit(self.confidence, "confidence")
        self.value = None if self.value is None else _num(self.value, "value")
        self.evidence = _plain(dict(self.evidence or {}))

    @property
    def weight(self):
        """How much this finding matters for decisions: severity × confidence."""
        return round(self.severity * self.confidence, 4)

    def mark(self, status, reason=""):
        if status not in STATUSES:
            raise SmartError(f"unknown status {status!r}")
        self.status = status
        if reason:
            self.reason = reason
        return self


@dataclass
class Proposal:
    """A recommendation for an existing processor – never applied by the core itself."""
    action: str
    source: str
    amount: float = 0.0              # dB for eq/gain/width/balance, Hz for hp/mono_below, 1 for on/off actions
    zone: str = ""
    freq: float = None               # eq centre (Hz)
    q: float = 1.0
    confidence: float = 1.0
    finding: str = ""                # key of the Finding it answers
    reason: str = ""
    params: list = None              # e.g. glue [thr, ratio]
    origin: str = "smart"            # 0.29: "user" = the user's explicit choice, "smart" = SMART's own idea
    locked: bool = False             # 0.29: blocked by a user choice – kept in the run for the report, never applied

    def __post_init__(self):
        if self.origin not in ORIGINS:
            raise SmartError(f"unknown origin {self.origin!r}")
        self.locked = bool(self.locked)
        if self.action not in ACTIONS:
            raise SmartError(f"unknown action {self.action!r}")
        if self.zone and self.zone not in ZONES:
            raise SmartError(f"unknown zone {self.zone!r}")
        self.amount = _num(self.amount, "amount")
        self.q = _num(self.q, "q")
        self.freq = None if self.freq is None else _num(self.freq, "freq")
        self.confidence = unit(self.confidence, "confidence")
        if self.action == "eq" and (self.freq is None or not 15 <= self.freq <= 22000 or self.q <= 0):
            raise SmartError("eq proposal needs freq 15..22000 Hz and q > 0")
        if self.params is not None:
            self.params = [_num(p, "params") for p in self.params]


@dataclass
class Decision:
    """What happened to one proposal: applied / skipped / unsafe, with the reason (for the SMART REPORT)."""
    proposal: Proposal
    status: str = "needs_action"
    reason: str = ""
    applied_amount: float = None

    def __post_init__(self):
        if isinstance(self.proposal, dict):
            self.proposal = Proposal(**self.proposal)
        if self.status not in STATUSES:
            raise SmartError(f"unknown status {self.status!r}")
        self.applied_amount = None if self.applied_amount is None else _num(self.applied_amount, "applied_amount")


def to_dict(obj):
    d = asdict(obj)
    d["_t"] = type(obj).__name__
    return d


_TYPES = {"Finding": Finding, "Proposal": Proposal, "Decision": Decision}


def from_dict(d):
    """Strict load: unknown type / missing or unknown fields -> SmartError (never a half-valid object)."""
    if not isinstance(d, dict):
        raise SmartError("not an object")
    d = dict(d)
    cls = _TYPES.get(d.pop("_t", None))
    if cls is None:
        raise SmartError("unknown result type")
    names = set(cls.__dataclass_fields__)
    extra = set(d) - names
    if extra:
        raise SmartError(f"unknown fields {sorted(extra)}")
    try:
        return cls(**d)
    except TypeError as e:
        raise SmartError(str(e)) from None
