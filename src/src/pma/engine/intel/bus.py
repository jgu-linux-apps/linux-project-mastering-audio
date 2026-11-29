"""SmartResult – what SMART modules found and proposed for one file, and how proposals reach the processors.

Modules add Findings and Proposals; Decisions record what happened to each proposal (applied, skipped, unsafe)
so the SMART REPORT can tell the honest story. to_recipe() turns accepted proposals into the recipe format the
existing processor already applies (doctor.apply_fixes) – no new DSP. Results are stored as JSON next to the
profile (CACHE_ROOT/intel/results/<fingerprint>-<scope>.json); a bad file is ignored, never half-loaded.
"""
import json
import os

from .. import album_smart as AS
from ..common import atomic_json, touch
from . import profile as P
from .types import SCHEMA, Decision, Finding, Proposal, SmartError, from_dict, to_dict

RESULTS = os.path.join(P.CACHE, "results")
EQ_KIND = {k: f[0] for k, _lo, _hi, f in AS.ZONES}       # zone -> filter type / default freq / q
EQ_F0 = {k: f[1] for k, _lo, _hi, f in AS.ZONES}
EQ_Q = {k: f[2] for k, _lo, _hi, f in AS.ZONES}
ACT_MIN = 0.25           # weight (severity × confidence) from which a finding is worth an action


class SmartResult:
    def __init__(self, path="", scope=""):
        self.path, self.scope = path, scope
        self.findings, self.proposals, self.decisions = [], [], []

    # ------------------------------------------------------------ building
    def find(self, key, source, severity, confidence=1.0, **kw):
        f = Finding(key=key, source=source, severity=severity, confidence=confidence, **kw)
        if f.status == "detected" and f.weight >= ACT_MIN:
            f.status = "needs_action"
        self.findings.append(f)
        return f

    def propose(self, action, source, **kw):
        p = Proposal(action=action, source=source, **kw)
        self.proposals.append(p)
        return p

    def decide(self, proposal, status, reason="", applied_amount=None):
        d = Decision(proposal=proposal, status=status, reason=reason, applied_amount=applied_amount)
        self.decisions.append(d)
        for f in self.findings:                          # the finding follows its proposal
            if proposal.finding and f.key == proposal.finding and f.source == proposal.source:
                f.mark(status if status != "needs_action" else f.status, reason)
        return d

    # ------------------------------------------------------------ views
    def by_status(self, status):
        return [f for f in self.findings if f.status == status]

    @property
    def nothing_to_do(self):
        """True when no finding needs action – a valid, reportable SMART result."""
        return not [f for f in self.findings if f.status == "needs_action"]

    def to_recipe(self, statuses=("corrected",)):
        """Proposals whose decision is in statuses -> doctor.apply_fixes recipe (eq as (kind, f0, gain, q))."""
        r = {"eq": []}
        for d in self.decisions:
            if d.status not in statuses:
                continue
            p = d.proposal
            amt = p.amount if d.applied_amount is None else d.applied_amount
            if p.action == "eq":
                kind = EQ_KIND.get(p.zone, "peak")
                r["eq"].append((kind, p.freq or EQ_F0.get(p.zone, 1000.0), round(amt, 2), p.q))
            elif p.action == "glue" and p.params and len(p.params) == 2:
                r["glue"] = list(p.params)
            elif p.action in ("dc", "polarity", "declip"):
                r[p.action] = True
            elif p.action in ("hp", "mono_below", "balance", "width"):
                r[p.action] = round(amt, 2)
        if not r["eq"]:
            r.pop("eq")
        return r

    # ------------------------------------------------------------ storage
    def to_dict(self):
        return dict(schema=SCHEMA, path=self.path, scope=self.scope,
                    findings=[to_dict(f) for f in self.findings],
                    proposals=[to_dict(p) for p in self.proposals],
                    decisions=[to_dict(d) for d in self.decisions])

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or d.get("schema") != SCHEMA:
            raise SmartError("result: wrong schema")
        r = cls(str(d.get("path", "")), str(d.get("scope", "")))
        r.findings = [from_dict(x) for x in d.get("findings", [])]
        r.proposals = [from_dict(x) for x in d.get("proposals", [])]
        decs = []
        for x in d.get("decisions", []):
            x = dict(x)
            if isinstance(x.get("proposal"), dict):
                x["proposal"].pop("_t", None)
            decs.append(from_dict(x))
        r.decisions = decs
        if not all(isinstance(f, Finding) for f in r.findings) or \
                not all(isinstance(p, Proposal) for p in r.proposals) or \
                not all(isinstance(x, Decision) for x in r.decisions):
            raise SmartError("result: mixed types")
        return r


def _rpath(path, scope):
    if not scope.replace("_", "").isalnum():
        raise SmartError("bad scope")
    return os.path.join(RESULTS, f"{P.fingerprint(path)}-{scope}.json")


def save(result):
    p = _rpath(result.path, result.scope)
    os.makedirs(RESULTS, exist_ok=True)
    atomic_json(p, result.to_dict())
    return p


def load(path, scope):
    """Stored result for (file, scope) or None (missing, file changed, corrupt or old schema)."""
    try:
        p = _rpath(path, scope)
        with open(p) as f:
            r = SmartResult.from_dict(json.load(f))
        touch(p)
        return r
    except (OSError, ValueError, SmartError, KeyError, TypeError):
        return None
