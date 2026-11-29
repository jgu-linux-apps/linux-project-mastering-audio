"""SMART Audio Intelligence (0.28) – shared core.

types   – Finding / Proposal / Decision: one JSON-safe result model for every SMART module
          (status: detected, needs_action, corrected, skipped, unsafe; confidence and severity 0..1)
profile – MaterialProfile: one measurement of a file (reuses refmatch.profile and its cache) + small
          chart facets (spectrum, waveform envelope, loudness curve, stereo) cached as compact JSON, never audio
bus     – SmartResult: what a module found and decided for one file; recommendations translated into the
          recipe format the existing processors already understand (doctor.apply_fixes)

Stage 2/7: infrastructure only – existing modules are not switched over yet, their behaviour is unchanged.
"""
from .types import (STATUSES, Decision, Finding, Proposal, SmartError)  # noqa: F401
