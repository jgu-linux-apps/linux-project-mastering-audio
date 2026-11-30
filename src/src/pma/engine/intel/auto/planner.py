"""Planner – ordered plan of steps from the analysis (profile, diagnosis, decide.plan decisions) + UserConstraints.

Order: dependencies first (topological), ties by phase: analyze -> defect -> tone -> dynamics -> qc.
Every EQ proposal shares ONE per-zone budget: decide.plan already spent it for the Doctor's own findings, other
steps' proposals go through decide.external (same budget, same LOCKS, HANDS_OFF for manual/sample).
The planner never proposes a forbidden action, never changes a required choice, never plans the same correction
twice and never adds an operation without a decision behind it. "Nothing to do" is a valid, explicit plan.
"""
from dataclasses import asdict, dataclass, field

from .. import decide as DE
from ..types import SmartError
from .steps import PHASES

ITEM_STATUSES = ("planned", "blocked_by_user", "needs_approval", "approved", "running", "done", "skipped",
                 "failed", "cancelled")


@dataclass
class PlanItem:
    step: str
    label: str
    phase: str
    deps: list = field(default_factory=list)
    status: str = "planned"
    reason: str = ""
    decisions: list = field(default_factory=list)     # indices into result.decisions
    error: str = ""
    rounds: int = 0

    def __post_init__(self):
        if self.status not in ITEM_STATUSES:
            raise SmartError(f"unknown step status {self.status!r}")
        if self.phase not in PHASES:
            raise SmartError(f"unknown phase {self.phase!r}")

    def set(self, status, reason=""):
        if status not in ITEM_STATUSES:
            raise SmartError(f"unknown step status {status!r}")
        self.status = status
        if reason:
            self.reason = reason

    def to_dict(self):
        return asdict(self)


def order(steps):
    """Topological order of the steps (deps that are not in the list are ignored), phase as tie-break."""
    ids = {s.id: s for s in steps}
    rank = {s.id: (PHASES.index(s.phase), i) for i, s in enumerate(steps)}
    done, out, visiting = set(), [], set()

    def visit(sid):
        if sid in done:
            return
        if sid in visiting:
            raise SmartError(f"step dependency cycle at {sid}")
        visiting.add(sid)
        for d in sorted((d for d in ids[sid].deps if d in ids), key=lambda d: rank[d]):
            visit(d)
        visiting.discard(sid)
        done.add(sid)
        out.append(ids[sid])

    for s in sorted(steps, key=lambda s: rank[s.id]):
        visit(s.id)
    return out


def _sig(p):
    return (p.action, p.zone, round(p.freq or 0.0), p.finding, p.source)


def build(ctx, steps):
    """-> [PlanItem]. ctx.out must hold the analysis (engine.analyze_signal). Decisions are added to ctx.result."""
    res = ctx.result
    if res is None:
        raise SmartError("plan without analysis")
    cons = ctx.constraints
    from ..material import Material
    mat = (ctx.out or {}).get("material")
    if isinstance(mat, dict):
        mat = Material(**{k: v for k, v in mat.items() if k != "cautious"})
    seen, items = set(), []
    for st in order(list(steps)):
        it = PlanItem(st.id, st.label, st.phase, list(st.deps))
        items.append(it)
        if st.id == "analyze":
            it.set("done", "auto_analyzed")
            continue
        ok, why = cons.allows(st.id)
        if not ok:
            it.set("blocked_by_user", why)
            continue
        key = cons.blocks_change(st.changes)
        if key:
            it.set("blocked_by_user", "auto_user_required:" + key)
            continue
        if not st.active:
            it.set("skipped", st.inactive_reason or "auto_step_later")
            continue
        ok, why = st.applies(ctx)
        if not ok:
            it.set("skipped", why or "auto_not_needed")
            continue
        props = st.propose(ctx)
        undecided = [p for p, d in props if d is None]
        decided = [d for p, d in props if d is not None]
        if undecided:                                   # one budget: decide.external, never a second one
            decided += DE.external(res, undecided, cons.preset, mat)
        for d in decided:
            p = d.proposal
            if d.status != "needs_action":
                continue
            ok, why = cons.allows(st.id, p.action)
            if not ok:
                p.locked = True
                d.status, d.reason = "skipped", why
                continue
            if _sig(p) in seen:
                d.status, d.reason = "skipped", "auto_duplicate"
                continue
            if p.action == "eq" and cons.intensity < 1.0:
                amt = (d.applied_amount if d.applied_amount is not None else p.amount) * cons.intensity
                if abs(amt) < DE.MIN_DB:
                    d.status, d.reason = "skipped", "auto_pref_intensity"
                    continue
                d.applied_amount = round(amt, 2)
            seen.add(_sig(p))
            it.decisions.append(res.decisions.index(d))
        if not it.decisions:
            it.set("skipped", "auto_nothing_approved")
    return items


def nothing_to_do(items):
    return not any(i.status in ("planned", "needs_approval", "approved") for i in items)
