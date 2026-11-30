"""Minimal verification (stage 2) – AUTO never calls a step "done" without checking its result.

artifact(): the step returned real audio (array, finite, same length/channels, not silenced, no overs).
compare(): the same measurements as engine.verify (doctor.analyze + doctor.diagnose before/after):
  - a new problem that was not there before -> rejected (the whole change)
  - an EQ move whose finding did not improve -> that decision is dropped ("dec_verify")
  - not enough data (silent, too short, measurement failed) -> "uncertain", never "verified"
A bigger change of a metric is NOT treated as better – only "the problem got smaller and nothing got worse".
"""
import numpy as np

from ... import doctor as D
from .. import decide as DE
from ..engine import _gap

MIN_SECONDS = 2.0
OVER = 1.0001            # sample peak above full scale = clipped result


def artifact(y, x):
    """-> (ok, reason)"""
    if not isinstance(y, np.ndarray) or y.ndim not in (1, 2) or y.size == 0:
        return False, "auto_v_no_audio"
    if not np.all(np.isfinite(y)):
        return False, "auto_v_not_finite"
    xs, ys = np.shape(x), np.shape(y)
    if xs[0] != ys[0] or (len(xs) > 1 and len(ys) > 1 and xs[1] != ys[1]):
        return False, "auto_v_shape"
    if float(np.max(np.abs(y))) > max(OVER, float(np.max(np.abs(x))) * 1.12):   # new overs (+1 dB vs a hot source)
        return False, "auto_v_over"
    if float(np.max(np.abs(x))) > 1e-4 and float(np.max(np.abs(y))) < 1e-5:
        return False, "auto_v_silenced"
    return True, ""


def _measure(a, fs, ctx_kind):
    m = D.analyze(np.asarray(a, dtype=np.float32), fs)
    if m.get("silent"):
        return None
    return {f["key"]: f for f in D.diagnose(m, ctx_kind)}


def compare(x, y, fs, result, ctx_kind="album"):
    """-> dict(status verified|rejected|uncertain, reason, new_problems, dropped [decision idx])."""
    if ctx_kind == "vocal":
        return compare_vocal(x, y, fs, result)
    if ctx_kind == "mix":
        return compare_mix(x, y, fs, result)
    out = dict(status="uncertain", reason="auto_v_no_data", new_problems=[], dropped=[])
    try:
        if x is None or y is None or len(x) < MIN_SECONDS * fs:
            return out
        before, after = _measure(x, fs, ctx_kind), _measure(y, fs, ctx_kind)
    except Exception as e:                       # measurement failure = no data, not a pass
        out["reason"] = "auto_v_measure_failed"
        out["error"] = str(e)[:200]
        return out
    if before is None or after is None:
        return out
    new_bad = [k for k, f in after.items() if f["sev"] in ("fix", "warn") and k not in before]
    if new_bad:
        out.update(status="rejected", reason="auto_v_new_problem", new_problems=new_bad)
        return out
    if result is not None:
        for i, d in enumerate(result.decisions):
            if d.status != "needs_action" or d.proposal.action != "eq":
                continue
            k = d.proposal.finding
            if k in after and after[k]["sev"] == "fix" and _gap(after[k]) >= _gap(before.get(k, after[k])):
                out["dropped"].append(i)
    if out["dropped"]:
        out.update(status="rejected", reason="auto_v_not_better")
    else:
        out.update(status="verified", reason="auto_v_ok")
    return out


def drop(result, idx):
    for i in idx:
        d = result.decisions[i]
        d.status, d.reason = "skipped", "dec_verify"
    return [d for d in DE.approved(result)]


# ---------------------------------------------------------------- vocals (0.29 stage 3)
# A vocal is not a finished song: no loudness/tone targets. Repair and Cleanup must leave the VOICE exactly as it
# was – same level, same sibilants, same dynamics – and only touch clicks / the noise between phrases.
V_LEVEL_DB = 0.5         # max level change of the sung/spoken parts
V_SIB_DB = 1.0           # max change of the sibilance band (4.5–10 kHz) in the sung/spoken parts
V_DYN_DB = 1.0           # max change of the dynamics (loud vs typical frames) in the sung/spoken parts
V_CUT = 0.01             # max share of voiced frames that may end up muted


def _frames(a, fs, hop):
    m = np.asarray(a, dtype=np.float64)
    m = m.mean(axis=1) if m.ndim == 2 else m
    n = len(m) // hop
    return m[:n * hop].reshape(n, hop)


def _db(v):
    return 10 * np.log10(np.maximum(v, 1e-12))


def compare_vocal(x, y, fs, result):
    """-> same dict as compare(). Checks on the parts where the voice is (pitch-detected and sounding):
    nothing muted that was voiced, level / sibilance / dynamics unchanged within tolerance, no new clipping,
    the result can be analysed again. More noise removed is NOT a score – only "voice intact"."""
    from ... import cleanup as CL
    from ... import smart as SM
    from ... import vocal as V
    out = dict(status="uncertain", reason="auto_v_no_data", new_problems=[], dropped=[], checks={})
    try:
        if x is None or y is None or len(x) < MIN_SECONDS * fs:
            return out
        hop = int(0.01 * fs)
        fx, fy = _frames(x, fs, hop), _frames(y, fs, hop)
        ex, ey = _db((fx ** 2).mean(axis=1)), _db((fy ** 2).mean(axis=1))
        sounding = ex > max(float(np.percentile(ex, 95)) - 30, -60)
        m = np.asarray(x, dtype=np.float32)
        m = m.mean(axis=1) if m.ndim == 2 else m
        import math
        from scipy import signal
        g = math.gcd(int(fs), 16000)
        f0, _h = V.detect_pitch(signal.resample_poly(m, 16000 // g, int(fs) // g).astype(np.float32), 16000)
        n = min(len(f0), len(ex))
        voiced = (f0[:n] > 0) & sounding[:n]
        if voiced.sum() < 50:                                   # < 0.5 s of voice: cannot judge
            return out
        muted = ey[:n] < -90
        cut = float((voiced & muted).sum() / voiced.sum())
        keep = voiced & ~muted
        lvl = float(np.mean(ey[:n][keep]) - np.mean(ex[:n][keep]))
        b, a = signal.butter(4, [4500 / (fs / 2), min(10000, fs / 2 * 0.95) / (fs / 2)], "band")
        sx = _db((_frames(signal.lfilter(b, a, m), fs, hop) ** 2).mean(axis=1))[:n]
        my = np.asarray(y, dtype=np.float32)
        my = my.mean(axis=1) if my.ndim == 2 else my
        sy = _db((_frames(signal.lfilter(b, a, my), fs, hop) ** 2).mean(axis=1))[:n]
        sib = float(np.mean(sy[keep]) - np.mean(sx[keep]))
        act = sounding[:n] & ~muted                              # whole performance incl. consonants
        dyn = lambda e: float(np.percentile(e[act], 95) - np.percentile(e[act], 10))  # noqa: E731
        dx = dyn(ex[:n])
        dd = dyn(ey[:n]) - dx
        thr = 0.999
        cx = sum(len(SM.flat_runs(c, thr)) for c in np.atleast_2d(np.asarray(x).T))
        cy = sum(len(SM.flat_runs(c, thr)) for c in np.atleast_2d(np.asarray(y).T))
        CL.analyze_cleanup(np.asarray(y, dtype=np.float32).reshape(len(y), -1), fs)      # can be analysed again
    except Exception as e:                                      # measurement failure = no data, not a pass
        out["reason"] = "auto_v_measure_failed"
        out["error"] = str(e)[:200]
        return out
    out["checks"] = dict(voice_cut=round(cut, 4), level_db=round(lvl, 2), sibilance_db=round(sib, 2),
                         dynamics_db=round(dd, 2), clip_before=cx, clip_after=cy)
    problems = []
    if cut > V_CUT:
        problems.append("voice_cut")
    if abs(lvl) > V_LEVEL_DB:
        problems.append("level")
    if abs(sib) > V_SIB_DB:
        problems.append("sibilance")
    if abs(dd) > max(V_DYN_DB * 0.5, min(V_DYN_DB, 0.15 * dx)):   # 1 dB, or 15 % of a narrow range
        problems.append("dynamics")
    if cy > cx:
        problems.append("clipping")
    if not problems:
        out.update(status="verified", reason="auto_v_vocal_ok")
        return out
    out.update(status="rejected", reason="auto_v_vocal_" + problems[0], new_problems=problems)
    if result is not None and problems == ["voice_cut"]:          # only the Cleanup cut the voice -> drop Cleanup
        out["dropped"] = [i for i, d in enumerate(result.decisions)
                          if d.status == "needs_action" and d.proposal.action == "clean"]
    return out


# ---------------------------------------------------------------- full mix (0.29 stage 4)
M_LUFS = 2.0             # corrective EQ/glue must not change the overall loudness by more (the export sets level)
M_LRA = 2.0              # max loss of loudness range (gentle glue only)
M_CORR = 0.1             # max drop of L/R correlation (phase)
M_WIDTH = 2.0            # max change of the side/mid ratio


def compare_mix(x, y, fs, result):
    """Album verification (Doctor before/after: new problem -> reject, EQ not better -> drop) + whole-mix limits:
    loudness, LRA, correlation, width, new clipping. Louder / more bass / more compression is not "better"."""
    out = compare(x, y, fs, result, "album")
    if out["status"] == "uncertain":
        return out
    try:
        from ... import smart as SM
        from .mix import mix_checks
        ck = mix_checks(x, y, fs)
        thr = 0.999
        cx = sum(len(SM.flat_runs(c, thr)) for c in np.atleast_2d(np.asarray(x).T))
        cy = sum(len(SM.flat_runs(c, thr)) for c in np.atleast_2d(np.asarray(y).T))
    except Exception as e:  # noqa: BLE001
        out.update(status="uncertain", reason="auto_v_measure_failed", error=str(e)[:200])
        return out
    b, a = ck["before"], ck["after"]
    out["checks"] = dict(ck, clip_before=cx, clip_after=cy)
    # a stereo repair is MEANT to change correlation / width (inverted channel, balance, width move)
    acts = {d.proposal.action for d in (result.decisions if result is not None else []) if d.status == "needs_action"}
    stereo_fix = bool(acts & {"polarity", "width", "balance", "mono_below"})
    probs = []
    if abs(a["lufs"] - b["lufs"]) > M_LUFS:
        probs.append("level")
    if b["lra"] - a["lra"] > M_LRA:
        probs.append("dynamics")
    if b["corr"] - a["corr"] > M_CORR:
        probs.append("phase")
    if not stereo_fix and abs(a["width"] - b["width"]) > M_WIDTH and b["width"] > -60:
        probs.append("width")
    if cy > cx:
        probs.append("clipping")
    if probs:
        out.update(status="rejected", reason="auto_v_mix_" + probs[0], new_problems=out["new_problems"] + probs,
                   dropped=[])
    return out


# ---------------------------------------------------------------- one verdict for every SMART module (0.29 stage 7)
# improved   – the problem got smaller and nothing got worse
# no_change  – nothing was changed (material already good, or nothing safe to do)
# worse      – the correction made it worse -> rolled back, the safer version is kept
# no_data    – not enough data to judge (silent, too short, measurement failed)
# uncertain  – measured, but the result is not clear -> the user's listening decides
# unsafe     – a problem was found that could not be corrected safely
OUTCOMES = ("improved", "no_change", "worse", "no_data", "uncertain", "unsafe")


def outcome(verify, changed, unfixed=0):
    """Runner / module verify dict (status verified|rejected|uncertain, reason) -> one of OUTCOMES.
    unfixed = problems that were detected but left as they are (not corrected safely)."""
    v = verify or {}
    st, why = v.get("status"), v.get("reason")
    if st == "rejected":
        return "worse"
    if not v:
        return "no_change" if not changed and not unfixed else "no_data"
    if st == "uncertain":
        return "no_data" if why in ("auto_v_no_data", "auto_v_measure_failed") else "uncertain"
    if not changed or why == "auto_v_unchanged":
        return "unsafe" if unfixed else "no_change"
    return "improved"


def findings_outcome(before, after, changed=True):
    """Doctor findings (lists of doctor.diagnose dicts) before / after a correction -> (outcome, new, fixed, left)."""
    if before is None or (changed and after is None):
        return "no_data", [], [], []
    b = {f["key"]: f for f in before if f.get("sev") in ("fix", "warn")}
    if not changed:
        return ("unsafe" if b else "no_change"), [], [], sorted(b)
    a = {f["key"]: f for f in after if f.get("sev") in ("fix", "warn")}
    new = sorted(k for k in a if k not in b)
    fixed = sorted(k for k in b if k not in a or _gap(a[k]) < _gap(b[k]))
    left = sorted(k for k in b if k in a)
    if new:
        return "worse", new, fixed, left
    if fixed:
        return "improved", new, fixed, left
    return ("uncertain" if b else "no_change"), new, fixed, left


def assessment(outcome_, failed=0, status=None):
    """OUTCOME -> the user's status: ready | partial | no_need | listen | unsafe."""
    if status == "error":
        return "unsafe"
    if outcome_ == "improved":
        return "partial" if failed else "ready"
    if outcome_ == "no_change":
        return "no_need" if not failed else "unsafe"
    if outcome_ in ("worse", "unsafe"):
        return "unsafe"
    return "listen"
