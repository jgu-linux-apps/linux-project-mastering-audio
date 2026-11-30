"""Step registry – adapters from the automation core to the EXISTING processors (no new DSP).

A Step says what it is (id, i18n label, phase, dependencies), whether it applies to the material, what it
proposes (Proposals, already decided by decide.plan or still to be decided via decide.external) and how it runs
the approved proposals through the existing processor. run() returns new audio (or None = audio unchanged)
and never writes the original file.

Active in 0.29 stage 2: analyze (engine.analyze_signal), repair (cleanup.repair_audio), doctor_fix
(doctor.apply_fixes). Prepared but INACTIVE (need their module's context; wired in later stages):
clean (VOCALS head/tail/gaps on VTrack), smart_vocal (inside vocal.render_track), refmatch (stage 4 – must go
through decide.external), album_plan (stage 5), loudness (album export chain), export_qc (export is never
part of an automatic run).
"""
from dataclasses import dataclass, field

import numpy as np

from .. import decide as DE

PHASES = ("analyze", "defect", "tone", "dynamics", "qc")


@dataclass
class AutoContext:
    path: str
    x: object                         # original audio (never modified)
    fs: int
    constraints: object
    out: dict = None                  # engine.analyze_signal output: material, result (SmartResult), recipe
    audio: object = None              # current audio of the chain (starts as a copy of x)
    meta: dict = field(default_factory=dict)

    @property
    def result(self):
        return (self.out or {}).get("result")


class Step:
    id = ""
    label = ""                        # i18n key for the report
    phase = "tone"
    deps = ()
    changes = ()                      # required keys this step would change (blocked when the user fixed them)
    active = True
    inactive_reason = ""

    def applies(self, ctx):
        return True, ""

    def propose(self, ctx):
        """-> [(Proposal, Decision or None)]. None = not decided yet -> the planner routes it via decide.external."""
        return []

    def run(self, ctx, approved):
        """approved: [Decision] -> new audio (np.ndarray) or None (no audio change)."""
        return None

    def cost(self, ctx):
        """Relative cost (≈ seconds per minute of audio) – for progress / scheduling."""
        return 1.0


def _decided(ctx, pred):
    res = ctx.result
    if res is None:
        return []
    return [(d.proposal, d) for d in DE.approved(res) if pred(d.proposal)]


class Analyze(Step):
    id, label, phase = "analyze", "auto_st_analyze", "analyze"

    def cost(self, ctx):
        return 2.0


class Repair(Step):
    id, label, phase, deps = "repair", "auto_st_repair", "defect", ("analyze",)

    def applies(self, ctx):
        return (bool(_decided(ctx, lambda p: p.action == "repair")), "auto_no_defects")

    def propose(self, ctx):
        return _decided(ctx, lambda p: p.action == "repair")

    def run(self, ctx, approved):
        from ... import cleanup as CL
        if not approved:
            return None
        y, _rep = CL.repair_audio(ctx.audio, ctx.fs)
        return y


class DoctorFix(Step):
    """Defect fixes + tonal moves decided by decide.plan (one EQ budget) -> doctor.apply_fixes."""
    id, label, deps = "doctor_fix", "auto_st_doctor", ("analyze", "repair")
    phase = "tone"

    def applies(self, ctx):
        return (bool(_decided(ctx, lambda p: p.action != "repair")), "auto_nothing_to_fix")

    def propose(self, ctx):
        return _decided(ctx, lambda p: p.action != "repair")

    def run(self, ctx, approved):
        from ... import doctor as D
        from ..bus import SmartResult
        tmp = SmartResult(ctx.path, "auto")
        tmp.decisions = list(approved)
        fx = tmp.to_recipe(statuses=("needs_action", "corrected"))
        if not fx:
            return None
        return D.apply_fixes(ctx.audio, ctx.fs, fx, ctx.meta.get("name", ""))


class _Prepared(Step):
    active = False
    inactive_reason = "auto_step_later"

    def applies(self, ctx):
        return False, self.inactive_reason


class Clean(_Prepared):
    id, label, phase, deps = "clean", "auto_st_clean", "defect", ("analyze",)


class SmartVocal(_Prepared):
    """Existing Smart Vocal (engine/smart.py inside vocal.render_track) – a processor, not a second brain."""
    id, label, phase, deps = "smart_vocal", "auto_st_smart_vocal", "tone", ("analyze", "repair")


class RefMatch(_Prepared):
    """Stage 4: EQ wishes of refmatch.plan go through decide.external (shared budget) – never around it."""
    id, label, phase, deps = "refmatch", "auto_st_refmatch", "tone", ("analyze", "doctor_fix")


class AlbumPlan(_Prepared):
    id, label, phase, deps = "album_plan", "auto_st_album", "dynamics", ("analyze", "doctor_fix")


class Loudness(_Prepared):
    id, label, phase, deps = "loudness", "auto_st_loudness", "dynamics", ("analyze",)
    changes = ()                     # uses the user's target / LUFS, never changes them


class ExportQC(_Prepared):
    id, label, phase, deps = "export_qc", "auto_st_export_qc", "qc", ("analyze",)
    inactive_reason = "auto_no_export"


REGISTRY = {s.id: s for s in (Analyze(), Repair(), DoctorFix(), Clean(), SmartVocal(), RefMatch(), AlbumPlan(),
                              Loudness(), ExportQC())}


def valid_audio(y):
    return isinstance(y, np.ndarray) and y.ndim in (1, 2) and y.size > 0
