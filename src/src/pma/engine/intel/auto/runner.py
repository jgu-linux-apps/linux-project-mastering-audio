"""AutomationRun – one SMART AUTO / SMART ASSISTED run over the plan: state, approval, execution, cache.

Two different acceptances (mandatory distinction):
  plan approval  – AUTO approves every step the constraints allow; ASSISTED waits for the user
                   (approve / reject steps or single operations); MANUAL never creates a run.
  audio approval – ALWAYS the user's (accept_audio); no mode accepts the rendered audio by itself and a run
                   never exports anything.
Execution: steps in plan order, each at most once per round, MAX_ROUNDS rounds (round 2 = only after the
verifier dropped corrections), MAX_STEPS step executions per run. Cancel token and time budget are checked
between steps; a cancelled / failed step's partial audio is discarded (the chain keeps the last good audio);
a failed step blocks the steps that depend on it, independent steps continue. The original is never written.
State: CACHE_ROOT/intel/runs/<run_id>.json (atomic write; a corrupt/old file is ignored, never half-loaded).
run_id = fingerprint(file) + constraints + mode + engine/processor versions -> a changed choice or processor
version never reuses an old run.
"""
import hashlib
import json
import os
import threading
import time

import numpy as np

from ... import cleanup as CL
from ... import doctor as D
from ... import refmatch as RM
from ... import smart as SM
from .... import VERSION as APP_VERSION
from ...common import atomic_json, touch
from .. import engine as E
from .. import profile as P
from ..bus import SmartResult
from ..types import SmartError
from . import planner as PL
from . import verify as VF
from .constraints import UserConstraints
from .steps import REGISTRY, AutoContext

AUTO_VERSION = 1
SCHEMA = 1
MODES = ("manual", "auto", "assisted")
MAX_ROUNDS = 2
MAX_STEPS = 24
TIMEOUT = 1800.0          # s per run (checked between steps)
RUNS = os.path.join(P.CACHE, "runs")
STATES = ("new", "awaiting_approval", "ready", "running", "done", "cancelled", "failed")


class CancelToken:
    def __init__(self):
        self._e = threading.Event()

    def cancel(self):
        self._e.set()

    @property
    def cancelled(self):
        return self._e.is_set()


def versions():
    return dict(app=APP_VERSION, auto=AUTO_VERSION, profile=P.VERSION, doctor=D.VERSION, cleanup=CL.VERSION,
                smart=SM.VERSION, refmatch=RM.VERSION, match=RM.MATCH_VERSION)


def make_id(fp, constraints, mode, vers=None):
    s = json.dumps(dict(fp=fp, c=constraints.to_dict(), m=mode, v=vers or versions()), sort_keys=True)
    return hashlib.sha1(s.encode()).hexdigest()[:24]


def _run_path(run_id):
    if not str(run_id).isalnum():
        raise SmartError("bad run id")
    return os.path.join(RUNS, f"{run_id}.json")


class AutomationRun:
    def __init__(self, mode, path, constraints, fingerprint):
        if mode not in MODES:
            raise SmartError(f"unknown mode {mode!r}")
        if mode == "manual":
            raise SmartError("auto_manual_no_run")          # MANUAL never runs the orchestrator
        self.mode, self.path, self.constraints, self.fingerprint = mode, path, constraints, fingerprint
        self.versions = versions()
        self.run_id = make_id(fingerprint, constraints, mode, self.versions)
        self.state, self.items, self.result, self.material = "new", [], None, None
        self.verify, self.errors, self.artifacts = None, [], {}
        self.rounds = self.executed = 0
        self.round_log = []                                 # 0.29 stage 7: what each round found/did/verified
        self.audio_accepted, self.resumed = False, False
        self.created = self.updated = time.time()

    # ------------------------------------------------------------ planning
    def prepare(self, ctx, steps=None, analyze=None):
        if ctx.out is None:
            ctx.out = (analyze or E.analyze_signal)(ctx.x, ctx.fs, ctx.path, ctx.constraints.preset)
        self.result, self.material = ctx.result, ctx.out.get("material")
        self.items = PL.build(ctx, steps or REGISTRY.values())
        for it in self.items:
            if it.status == "planned":
                it.set("approved" if self.mode == "auto" else "needs_approval",
                       "auto_auto_approved" if self.mode == "auto" else "auto_wait_user")
        self.state = "awaiting_approval" if self.pending() else "ready"
        self.save()
        return self

    def pending(self):
        return [i for i in self.items if i.status == "needs_approval"]

    def item(self, sid):
        for i in self.items:
            if i.step == sid:
                return i
        raise SmartError(f"no step {sid}")

    def approve(self, step_ids=None):
        """ASSISTED: the user approves steps (None = all pending)."""
        for it in self.pending():
            if step_ids is None or it.step in step_ids:
                it.set("approved", "auto_user_approved")
        self.state = "awaiting_approval" if self.pending() else "ready"
        self.save()

    def reject(self, step_ids=(), decisions=()):
        """ASSISTED: the user rejects whole steps or single operations (decision indices) – they are never run."""
        for it in self.items:
            if it.step in step_ids and it.status in ("needs_approval", "approved", "planned"):
                it.set("skipped", "auto_user_rejected")
                for i in it.decisions:
                    self._skip(i, "auto_user_rejected")
        for i in decisions:
            self._skip(i, "auto_user_rejected")
        for it in self.items:
            if it.status in ("needs_approval", "approved") and not self._live(it):
                it.set("skipped", "auto_user_rejected")
        self.state = "awaiting_approval" if self.pending() else "ready"
        self.save()

    def _skip(self, i, reason):
        d = self.result.decisions[i]
        if d.status == "needs_action":
            d.status, d.reason = "skipped", reason

    def _live(self, it):
        return [self.result.decisions[i] for i in it.decisions if self.result.decisions[i].status == "needs_action"]

    # ------------------------------------------------------------ execution
    def execute(self, ctx, steps=None, cancel=None, timeout=TIMEOUT, ctx_kind="album"):
        """Runs the approved steps. -> rendered audio, or None (nothing changed / rejected / cancelled).
        The audio is only a proposal: accept_audio() is the user's separate decision."""
        if self.mode == "manual":
            raise SmartError("auto_manual_no_run")
        reg = {s.id: s for s in (steps or REGISTRY.values())}
        t0 = time.monotonic()
        x = np.asarray(ctx.x, dtype=np.float32)
        for it in self.items:
            if it.status == "needs_approval":
                it.set("skipped", "auto_not_approved")
            elif it.status == "done" and it.step != "analyze":          # resume: render again (audio is not cached)
                it.set("approved", "auto_resumed")
        self.state, self.audio_accepted, self.verify = "running", False, None
        self.round_log = []
        final = None
        for rnd in range(1, MAX_ROUNDS + 1):
            self.rounds = rnd
            ctx.audio = x.copy()
            changed = False
            for it in self.items:
                if it.status != "approved":
                    continue
                if cancel is not None and cancel.cancelled:
                    return self._stop("cancelled", "auto_cancelled")
                if timeout is not None and time.monotonic() - t0 > timeout:
                    return self._stop("cancelled", "auto_timeout")
                if self.executed >= MAX_STEPS:
                    return self._stop("failed", "auto_max_steps")
                bad = [d for d in it.deps if self._dep_status(d) in ("failed", "cancelled")]
                if bad:
                    it.set("skipped", "auto_dep_failed:" + bad[0])
                    continue
                live = self._live(it)
                if not live:
                    it.set("skipped", "dec_verify")
                    continue
                st = reg.get(it.step)
                if st is None or not st.active:
                    it.set("failed", "auto_step_unavailable")
                    continue
                it.set("running")
                it.rounds += 1
                self.executed += 1
                try:
                    y = st.run(ctx, live)
                except Exception as e:                      # one processor's error never kills the run
                    it.set("failed", "auto_step_error")
                    it.error = f"{type(e).__name__}: {e}"[:300]
                    self.errors.append(dict(step=it.step, error=it.error))
                    continue
                if cancel is not None and cancel.cancelled:   # finished after cancel -> discard its audio
                    it.set("cancelled", "auto_cancelled")
                    return self._stop("cancelled", "auto_cancelled")
                if y is not None:
                    ok, why = VF.artifact(y, x)
                    if not ok:
                        it.set("failed", why)
                        self.errors.append(dict(step=it.step, error=why))
                        continue
                    ctx.audio = np.asarray(y, dtype=np.float32)
                    changed = True
                    self.artifacts[it.step] = dict(changed=True, round=rnd,
                                                   peak=round(float(np.max(np.abs(ctx.audio))), 4))
                else:
                    self.artifacts[it.step] = dict(changed=False, round=rnd)
                it.set("done", "auto_done")
            if not changed:
                final = None
                if rnd == 1 or not self.round_log:
                    self.round_log.append(dict(round=rnd, steps=[], status="unchanged", reason="auto_v_unchanged",
                                               new_problems=[], dropped=[], next=False))
                if self.verify is None:
                    self.verify = dict(status="verified", reason="auto_v_unchanged", new_problems=[], dropped=[])
                break
            v = VF.compare(x, ctx.audio, ctx.fs, self.result, ctx_kind)
            self.verify = v
            ran = [it.step for it in self.items if it.step in self.artifacts and self.artifacts[it.step].get("round") == rnd
                   and it.step != "analyze"]
            self.round_log.append(dict(round=rnd, steps=ran, status=v["status"], reason=v.get("reason"),
                                       new_problems=list(v.get("new_problems") or []),
                                       dropped=[self.result.decisions[i].proposal.finding for i in v.get("dropped") or []]
                                       if self.result else [],
                                       next=v["status"] == "rejected" and rnd < MAX_ROUNDS))
            if v["status"] != "rejected":
                final = ctx.audio
                break
            idx = v["dropped"] or [i for i, d in enumerate(self.result.decisions) if d.status == "needs_action"]
            VF.drop(self.result, idx)
            final = None
            if rnd < MAX_ROUNDS:
                for it in self.items:                       # next round: only steps that still have work
                    if it.status == "done" and it.step != "analyze":
                        it.set("approved", "auto_round2")
        if self.verify and self.verify["status"] == "rejected":
            final = None                                    # still worse after MAX_ROUNDS -> keep the original
        self.state = "done"
        self.save()
        return final

    def _dep_status(self, sid):
        for i in self.items:
            if i.step == sid:
                return i.status
        return None

    def _stop(self, state, reason):
        for it in self.items:
            if it.status in ("approved", "running", "needs_approval"):
                it.set("cancelled" if state == "cancelled" else "skipped", reason)
        self.state = state
        self.errors.append(dict(step="", error=reason))
        self.save()
        return None                                         # partial audio is discarded

    def accept_audio(self):
        """The USER accepted the rendered result (never called by the core)."""
        if self.state != "done":
            raise SmartError("auto_accept_not_done")
        self.audio_accepted = True
        self.save()

    # ------------------------------------------------------------ report contract (report.automation later)
    def summary(self):
        res = self.result
        decs = res.decisions if res else []
        ops, seen = [], set()

        def op(step, d):
            p = d.proposal
            ops.append(dict(step=step, action=p.action, zone=p.zone, finding=p.finding, origin=p.origin,
                            locked=p.locked, amount=d.applied_amount if d.applied_amount is not None else p.amount,
                            status=d.status, reason=d.reason))
        ids = {i.step for i in self.items}
        for it in self.items:
            for i in it.decisions:
                seen.add(i)
                op(it.step, decs[i])
        for i, d in enumerate(decs):              # decided by a step before planning (e.g. "same zone") – keep visible
            step = {"doctor": "doctor_fix"}.get(d.proposal.source, d.proposal.source)
            if i not in seen and d.status == "skipped" and step in ids and d.reason.startswith("auto_"):
                op(step, d)
        by = lambda *s: [dict(step=i.step, label=i.label, reason=i.reason, error=i.error) for i in self.items
                         if i.status in s]
        v = self.verify or {}
        attention = by("failed") + ([dict(step="verify", reason=v.get("reason"))]
                                    if v.get("status") in ("uncertain", "rejected") else [])
        return dict(mode=self.mode, state=self.state, run_id=self.run_id,
                    detected=[dict(key=f.key, source=f.source, status=f.status, reason=f.reason)
                              for f in (res.findings if res else [])],
                    planned=[i.step for i in self.items if i.step != "analyze" and i.status not in
                             ("skipped", "blocked_by_user")],
                    approved=[i.step for i in self.items if i.status in ("approved", "running", "done")],
                    done=by("done"), skipped=by("skipped"), blocked_by_user=by("blocked_by_user"),
                    failed=by("failed"), cancelled=by("cancelled"), operations=ops,
                    verified=v.get("status") == "verified", verify=v, attention=attention, rounds=list(self.round_log),
                    nothing_to_do=PL.nothing_to_do(self.items) and self.state != "running",
                    audio_accepted=self.audio_accepted, versions=self.versions)

    # ------------------------------------------------------------ storage
    def to_dict(self):
        return dict(schema=SCHEMA, run_id=self.run_id, mode=self.mode, path=self.path, fingerprint=self.fingerprint,
                    constraints=self.constraints.to_dict(), versions=self.versions, state=self.state,
                    items=[i.to_dict() for i in self.items], result=self.result.to_dict() if self.result else None,
                    material=self.material, verify=self.verify, errors=self.errors, artifacts=self.artifacts,
                    rounds=self.rounds, executed=self.executed, audio_accepted=self.audio_accepted,
                    round_log=self.round_log, created=self.created, updated=self.updated)

    def save(self):
        self.updated = time.time()
        os.makedirs(RUNS, exist_ok=True)
        atomic_json(_run_path(self.run_id), self.to_dict())

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or d.get("schema") != SCHEMA:
            raise SmartError("run: wrong schema")
        cons = UserConstraints.from_dict(d["constraints"])
        r = cls(d["mode"], str(d["path"]), cons, str(d["fingerprint"]))
        if r.run_id != d["run_id"] or d.get("versions") != r.versions:
            raise SmartError("run: stale (versions/constraints changed)")
        if d["state"] not in STATES:
            raise SmartError("run: bad state")
        r.state = d["state"]
        r.items = [PL.PlanItem(**i) for i in d["items"]]
        r.result = SmartResult.from_dict(d["result"]) if d.get("result") else None
        n = len(r.result.decisions) if r.result else 0
        if any(not 0 <= j < n for i in r.items for j in i.decisions):
            raise SmartError("run: decision index out of range")
        r.material, r.verify = d.get("material"), d.get("verify")
        r.errors, r.artifacts = list(d.get("errors") or []), dict(d.get("artifacts") or {})
        r.rounds, r.executed = int(d.get("rounds", 0)), int(d.get("executed", 0))
        r.audio_accepted = bool(d.get("audio_accepted"))
        r.round_log = [x for x in (d.get("round_log") or []) if isinstance(x, dict)]
        r.created, r.updated = float(d["created"]), float(d["updated"])
        return r


def load(run_id):
    """Stored run or None (missing, corrupt, old schema, stale versions) – never raises."""
    try:
        p = _run_path(run_id)
        with open(p) as f:
            r = AutomationRun.from_dict(json.load(f))
        touch(p)
        return r
    except (OSError, ValueError, SmartError, KeyError, TypeError, IndexError):
        return None


def start(mode, path, x, fs, constraints, steps=None, analyze=None, name=""):
    """-> (run, ctx). Reuses a cached run with the same file, constraints, mode and versions (state kept),
    otherwise analyses and plans anew. MANUAL -> SmartError (the orchestrator is not used)."""
    if mode == "manual":
        raise SmartError("auto_manual_no_run")
    fp = P.fingerprint(path)
    ctx = AutoContext(path, x, fs, constraints, meta=dict(name=name))
    old = load(make_id(fp, constraints, mode))
    if old is not None and old.fingerprint == fp and old.state in ("awaiting_approval", "ready", "done") \
            and old.result is not None:
        old.resumed = True
        ctx.out = dict(result=old.result, material=old.material)
        old.state = "awaiting_approval" if old.pending() else ("done" if old.state == "done" else "ready")
        return old, ctx
    run = AutomationRun(mode, path, constraints, fp)
    run.prepare(ctx, steps, analyze)
    return run, ctx
