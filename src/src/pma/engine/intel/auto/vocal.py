"""SMART AUTO for one project vocal (0.29 stage 3) – the automation core over the EXISTING vocal processors.

VOCALS is non-destructive: Repair = a repaired copy in the cache (cleanup.repair_path, VTrack.repaired),
Cleanup = one timeline edit ["clean", head, tail, gaps] (cleanup.cleanup_path / apply_clean), Smart Vocal =
the user's preset rendered by vocal.render_track (engine/smart.py adapt()). SMART AUTO therefore only decides
whether Repair and Cleanup are needed; Smart Vocal is not re-decided here – it is reported as "applied by your
preset" (or blocked by smart_off). Nothing is applied to the project in this job: the result goes back to
the page, which applies it only after the user accepts (one Undo step).

run_track() is a process-pool job (module level, plain arguments, JSON-safe result).
"""
import hashlib
import os

import numpy as np

from ... import batch as BT
from ... import cleanup as CL
from ... import dsp
from ...common import atomic_write
from .. import decide as DE
from .. import diagnose as DG
from ..bus import SmartResult
from ..material import Material
from . import runner as RN
from .constraints import UserConstraints
from .steps import AutoContext, Step


class VAnalyze(Step):
    id, label, phase = "analyze", "auto_st_analyze", "analyze"


class VRepair(Step):
    """Clicks / short clipped peaks -> cleanup.repair_path (same function as Smart Repair, same cached copy)."""
    id, label, phase, deps = "repair", "auto_st_repair", "defect", ("analyze",)

    def applies(self, ctx):
        v = ctx.out["vocal"]
        return (bool(v["repaired"]) and any(d.proposal.action == "repair" for d in DE.approved(ctx.result)),
                "auto_v_no_repair")

    def propose(self, ctx):
        return [(d.proposal, d) for d in DE.approved(ctx.result) if d.proposal.action == "repair"]

    def run(self, ctx, approved):
        y, _fs = CL.load(ctx.out["vocal"]["repaired"])
        ctx.meta["repaired"] = ctx.out["vocal"]["repaired"]
        return y


class VClean(Step):
    """Noise before/after the take and in pauses -> the same 'clean' edit as Smart Cleanup (breaths are kept)."""
    id, label, phase, deps = "clean", "auto_st_clean", "defect", ("analyze", "repair")

    def applies(self, ctx):
        v = ctx.out["vocal"]
        if v["already"]:
            return False, "auto_v_already_clean"
        return (bool(v["op"]) and any(d.proposal.action == "clean" for d in DE.approved(ctx.result)),
                "auto_v_no_clean")

    def propose(self, ctx):
        return [(d.proposal, d) for d in DE.approved(ctx.result) if d.proposal.action == "clean"]

    def run(self, ctx, approved):
        op = ctx.out["vocal"]["op"]
        ctx.meta["clean_op"] = op
        return CL.apply_clean(np.array(ctx.audio, dtype=np.float32, copy=True), ctx.fs, op)


class VSmartVocal(Step):
    """The existing Smart Vocal of the user's preset – not decided again here (no second brain)."""
    id, label, phase, deps = "smart_vocal", "auto_st_smart_vocal", "tone", ("analyze",)

    def applies(self, ctx):
        return False, "auto_sv_by_preset"


STEPS = (VAnalyze(), VRepair(), VClean(), VSmartVocal())


def constraints_for(preset, smart_off=False, offset_ms=None, backing=None, manual=None):
    """The VOCALS choices of one track -> UserConstraints (all explicit = required, never changed by SMART)."""
    meta = dict(offset_ms=offset_ms, backing=backing, manual=bool(manual))
    return UserConstraints(required=dict(preset=preset, smart_off=bool(smart_off),
                                         meta={k: v for k, v in meta.items() if v is not None}))


def analyze(path, already_clean=False, preset=None):
    """Vocal analysis: material kind + existing Repair and Cleanup analyses -> SmartResult with decide.plan
    decisions (defect rules; tone is not touched for vocals). -> (out dict, original audio, fs)."""
    x, fs = CL.load(path)
    kind, det = BT.classify(x, fs)
    repaired, rep = CL.repair_path(path)
    op, cres = CL.cleanup_path(repaired or path)
    res = SmartResult(path, "vauto")
    res.findings += DG.from_repair(rep)
    if op and not already_clean:
        noisy = "low_contrast" in cres.get("notes", [])
        res.find("vocal_noise_pauses", "cleanup", 0.5, 0.6 if noisy else 0.9, status="needs_action",
                 reason="auto_v_f_pauses", evidence=dict(fix=dict(clean=1)))
    is_vocal = kind != BT.OTHER
    mat = Material(role="vocal" if is_vocal else "other", confidence=0.9 if is_vocal else 0.3,
                   evidence=dict(kind=kind, **det))
    DE.plan(res, mat, preset)
    out = dict(result=res, material=mat.to_dict(), recipe={},
               vocal=dict(kind=kind, repaired=repaired, rep=rep, op=op, clean=cres, already=bool(already_clean)))
    return out, x, fs


def _preview(run_id, y, fs):
    d = os.path.join(RN.RUNS, "audio")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{run_id}.wav")
    atomic_write(p, np.asarray(y, dtype=np.float32), fs, "FLOAT")
    return p


def run_track(path, preset, smart_off=False, already_clean=False, offset_ms=None, backing=None, manual=None,
              name=""):
    """Pool job: one vocal through SMART AUTO. Returns a JSON-safe dict:
    skip (reason) | summary, verify, repaired (copy path or None), op (clean edit or None), after (preview wav
    or None), lufs before/after, vocal analysis for the report, smart notes (preset's own Smart Vocal)."""
    cons = constraints_for(preset, smart_off, offset_ms, backing, manual)
    if smart_off:
        return dict(skip="auto_v_skip_smart_off", name=name)
    if preset == "sample":
        return dict(skip="auto_v_skip_sample", name=name)
    out, x, fs = analyze(path, already_clean, preset)
    v = out["vocal"]
    if v["kind"] == BT.OTHER:
        return dict(skip="auto_v_skip_not_vocal", name=name, kind=v["kind"])
    from ..profile import fingerprint
    ctx = AutoContext(path, x, fs, cons, out=out, meta=dict(name=name))
    run = RN.AutomationRun("auto", path, cons, fingerprint(path))
    run.prepare(ctx, STEPS)
    y = run.execute(ctx, STEPS, ctx_kind="vocal")
    s = run.summary()
    done = {i["step"] for i in s["done"]}
    before_lufs = float(dsp.integrated_lufs(x, fs))
    after = _preview(run.run_id, y, fs) if y is not None else None
    return dict(name=name, path=path, run_id=run.run_id, summary=s, verify=run.verify,
                repaired=v["repaired"] if "repair" in done and y is not None else None,
                op=v["op"] if "clean" in done and y is not None else None,
                after=after, lufs_before=round(before_lufs, 2),
                lufs_after=round(float(dsp.integrated_lufs(y, fs)), 2) if y is not None else None,
                rep=v["rep"], clean=v["clean"], kind=v["kind"],
                key=hashlib.sha1(f"{path}|{run.run_id}".encode()).hexdigest()[:12])


def verify_choice(path, repaired=None, op=None, tag="sel"):
    """Pool job (SMART ASSISTED): the user approved only part of the plan -> build exactly that result from the
    existing processors' outputs (repaired copy and/or the clean edit), verify it as a vocal, preview it."""
    from . import verify as VF
    x, fs = CL.load(path)
    y = CL.load(repaired)[0] if repaired else np.array(x, copy=True)
    if op:
        y = CL.apply_clean(np.array(y, dtype=np.float32, copy=True), fs, op)
    v = VF.compare_vocal(x, y, fs, None)
    if v["status"] == "rejected":
        return dict(after=None, verify=v, repaired=None, op=None, lufs_after=None)
    after = _preview(tag, y, fs)
    return dict(after=after, verify=v, repaired=repaired, op=op, lufs_after=round(float(dsp.integrated_lufs(y, fs)), 2))
