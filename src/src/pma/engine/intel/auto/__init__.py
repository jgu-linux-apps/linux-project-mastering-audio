"""Smart Automation Core (0.29) – one orchestrator for SMART AUTO and SMART ASSISTED over the existing processors.

constraints – UserConstraints: required (untouchable user choices) > preferences > SMART decision; forbidden
steps/actions. A missing option is not a ban.
steps       – Step interface + registry of adapters to existing functions (no new DSP); inactive adapters are
              declared, not faked.
planner     – ordered plan (dependencies, phases), one EQ budget (decide.plan + decide.external), no forbidden,
              no duplicate, explicit "nothing to do".
runner      – AutomationRun: plan approval (AUTO automatic, ASSISTED by the user) separate from audio approval
              (always the user), cancel/timeout/errors, MAX_ROUNDS/MAX_STEPS, JSON state in cache.
verify      – minimal verification: valid artifact, before/after measurements, uncertain when data is missing.

MANUAL does not import or use this package. Stage 2/8: core only – no GUI is wired yet.
"""
from .constraints import UserConstraints  # noqa: F401
from .runner import (MAX_ROUNDS, MAX_STEPS, MODES, AutomationRun, CancelToken, load, start)  # noqa: F401
from .steps import REGISTRY, AutoContext, Step  # noqa: F401
