"""SMART engine entry point: one decode -> profile, material, diagnosis, decisions, (optional) verification.

analyze_path(path, preset, album) is a process-pool job (module level, picklable args, JSON-safe result).
verify(x, fs, result) renders the approved recipe with the existing processors in memory, re-measures and
drops a correction that did not help or created a new problem (the original is never written).
"""
import numpy as np

from .. import analysis as A
from .. import batch as BT
from .. import cleanup as CL
from .. import doctor as D
from . import decide as DE
from . import diagnose as DG
from . import material as MA
from . import profile as P
from .bus import SmartResult


def analyze_signal(x, fs, path, preset=None, album=False, scope="smart"):
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    prof = P.cached(path) if path else None
    if prof is None:
        prof = P.build_signal(x, fs, path) if path else dict(core=None)
        if path:
            prof = P.store(path, prof)
    core = prof["core"]
    m = D.analyze(x, fs)
    voice = BT.classify(x, fs) if not m.get("silent") else ("other", {})
    mat = MA.classify(core, m, voice, album=album)
    ctx = "vocal" if mat.role == "vocal" else "album"
    m["_ctx"] = ctx
    res = SmartResult(path, scope)
    if m.get("silent"):
        res.find("silent", "doctor", 0.9, 1.0, status="unsafe", reason="silent_why")
        return dict(material=mat.to_dict(), result=res, recipe={}, nothing=True)
    res.findings += DG.from_doctor(m, D.diagnose(m, ctx), base_conf=1.0)
    _y, rep = CL.repair_audio(x, fs)
    del _y
    res.findings += DG.from_repair(rep)
    res.findings += DG.from_core(core)
    DE.plan(res, mat, preset)
    return dict(material=mat.to_dict(), result=res, recipe=DE.recipe(res), nothing=not DE.approved(res))


def analyze_path(path, preset=None, album=False, scope="smart"):
    """Pool job -> dict(material, result (dict), recipe, nothing)."""
    x, fs = A._load_any(path)
    out = analyze_signal(x, fs, path, preset, album, scope)
    out["result"] = out["result"].to_dict()
    return out


def render(x, fs, recipe, name=""):
    """Approved recipe through the existing processors (repair first, then the Doctor chain)."""
    y = np.asarray(x, dtype=np.float32)
    if recipe.get("repair"):
        y, _rep = CL.repair_audio(y, fs)
    fx = {k: v for k, v in recipe.items() if k != "repair"}
    return D.apply_fixes(y, fs, fx, name) if fx else y


def verify(x, fs, out, name=""):
    """Re-measures the rendered result. A tonal move is kept only when its finding improved and no new defect
    appeared; otherwise it is marked skipped ('dec_verify'). Returns (rendered audio or None, out)."""
    res, rec = out["result"], out["recipe"]
    if not rec:
        return None, out
    y = render(x, fs, rec, name)
    before = {f["key"]: f for f in D.diagnose(D.analyze(x, fs), "album")}
    after = {f["key"]: f for f in D.diagnose(D.analyze(y, fs), "album")}
    new_bad = [k for k, f in after.items() if f["sev"] in ("fix", "warn") and k not in before]
    changed = False
    for d in DE.approved(res):
        k = d.proposal.finding
        if new_bad or (d.proposal.action == "eq" and k in after and after[k]["sev"] == "fix"
                       and _gap(after[k]) >= _gap(before.get(k, after[k]))):
            d.status, d.reason = "skipped", "dec_verify"
            changed = True
        else:
            d.status = "corrected"
            for f in res.findings:
                if f.key == k:
                    f.mark("corrected")
    if changed:
        out["recipe"] = DE.recipe(res)
        out["nothing"] = not out["recipe"]
        y = render(x, fs, out["recipe"], name) if out["recipe"] else None
    return y, out


def _gap(f):
    try:
        return abs(float(str(f["value"]).replace("−", "-").split()[0]))
    except (ValueError, IndexError, KeyError):
        return 0.0
