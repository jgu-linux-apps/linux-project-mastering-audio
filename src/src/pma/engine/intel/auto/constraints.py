"""UserConstraints – what the user chose before SMART runs, and what SMART may decide on its own.

Hierarchy: explicit user choice (required) > preference > SMART decision.
  required    – explicit, untouchable choices (preset, reference + include, mastering style, loudness target,
                LUFS, mode, export formats/quality, metadata …). SMART reads them, never changes them.
  preferences – soft wishes (character, intensity 0..1). They can only make SMART more careful, never bolder.
  forbidden   – step ids or actions SMART must not run (smart_off -> "smart_vocal", disabled processors,
                operations the user rejected in ASSISTED). Preset hands-off/LOCKS stay in decide.py.
An option that is NOT set is not a ban – SMART may decide it within the module's limits.
"""
import hashlib
import json
from dataclasses import dataclass, field

from ..types import ACTIONS, SmartError, _plain, unit

REQUIRED_KEYS = ("preset", "smart_off", "reference", "ref_include", "style", "target", "manual_lufs", "mode",
                 "formats", "wav_quality", "meta", "one_file", "gap", "xfade", "out_dir", "codec")
PREF_KEYS = ("character", "intensity")


@dataclass
class UserConstraints:
    required: dict = field(default_factory=dict)
    preferences: dict = field(default_factory=dict)
    forbidden: list = field(default_factory=list)

    def __post_init__(self):
        if not isinstance(self.required, dict) or not isinstance(self.preferences, dict):
            raise SmartError("constraints: required/preferences must be objects")
        bad = set(self.required) - set(REQUIRED_KEYS)
        if bad:
            raise SmartError(f"constraints: unknown required {sorted(bad)}")
        bad = set(self.preferences) - set(PREF_KEYS)
        if bad:
            raise SmartError(f"constraints: unknown preference {sorted(bad)}")
        # None = "not set" – not a choice and not a ban
        self.required = _plain({k: v for k, v in self.required.items() if v is not None})
        self.preferences = _plain({k: v for k, v in self.preferences.items() if v is not None})
        if "intensity" in self.preferences:
            self.preferences["intensity"] = unit(self.preferences["intensity"], "intensity")
        fb = set(str(x) for x in (self.forbidden or []))
        if self.required.get("smart_off"):
            fb.add("smart_vocal")
        self.forbidden = sorted(fb)

    # ------------------------------------------------------------ queries
    @property
    def preset(self):
        return self.required.get("preset")

    @property
    def intensity(self):
        return self.preferences.get("intensity", 1.0)

    def is_set(self, key):
        return key in self.required

    def allows(self, step_id, action=None):
        """-> (ok, reason). A step or an action the user switched off is blocked; anything not mentioned is allowed."""
        if step_id in self.forbidden:
            return False, "auto_user_forbidden_step"
        if action and action in self.forbidden:
            return False, "auto_user_forbidden_action"
        return True, ""

    def blocks_change(self, keys):
        """Keys a step would change -> the first one the user fixed explicitly (or None)."""
        for k in keys or ():
            if k in self.required:
                return k
        return None

    def with_forbidden(self, *items):
        """New constraints with more bans (e.g. operations the user rejected) – the original stays as it was."""
        return UserConstraints(dict(self.required), dict(self.preferences), list(self.forbidden) + list(items))

    # ------------------------------------------------------------ storage / cache key
    def to_dict(self):
        return dict(required=self.required, preferences=self.preferences, forbidden=self.forbidden)

    @classmethod
    def from_dict(cls, d):
        if not isinstance(d, dict) or set(d) - {"required", "preferences", "forbidden"}:
            raise SmartError("constraints: bad object")
        return cls(dict(d.get("required") or {}), dict(d.get("preferences") or {}), list(d.get("forbidden") or []))

    def key(self):
        return hashlib.sha1(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()[:16]


KNOWN_FORBIDDEN = set(ACTIONS)        # actions; step ids are checked against the registry by the planner
