"""SMART AUTO for one full stereo mix in ALBUM (0.29 stage 4) – one plan for Doctor + Reference Matching + loudness.

Order (logical; a step runs only when the plan needs it):
  analyze   – engine.analyze_signal: profile, material, Doctor findings, decide.plan (Doctor's moves spend the
              shared per-zone EQ budget first; LOCKS of the master style, HANDS_OFF)
  doctor_fix– approved Doctor decisions -> doctor.apply_fixes
  refmatch  – only with the user's reference: refmatch.compare/plan (existing rules, character LOCKS); its EQ wishes
              go through decide.external (same budget); a zone the Doctor already corrected in the same direction is
              not corrected twice. Renders ONE merged recipe from the original -> identical to doctor.fix_path.
  loudness  – never changes the user's target: the export does the level; SMART only checks what reaching it means
              (gain, true peak vs ceiling) and reports a conflict.
  export_qc / album_plan – not part of a single-song automatic run (export is the user's decision; album = stage 5).
Repair of clicks is a vocal tool – on a finished mix it is only reported.
The accepted result is the existing Doctor copy mechanism (fix_path + recipe in the project).
"""
import numpy as np

from ... import album_smart as AS
from ... import doctor as D
from ... import dsp
from ... import normalize as N
from ... import refmatch as RM
from ...common import load
from .. import decide as DE
from .. import engine as E
from ..bus import SmartResult
from . import runner as RN
from .constraints import UserConstraints
from .steps import AutoContext, DoctorFix, Step

ZONE_F = {k: f for k, _lo, _hi, f in AS.ZONES}


class MAnalyze(Step):
    id, label, phase = "analyze", "auto_st_analyze", "analyze"


class MDoctor(DoctorFix):
    id, label, deps = "doctor_fix", "auto_st_doctor", ("analyze",)

    def applies(self, ctx):
        return (bool(self.propose(ctx)), "auto_nothing_to_fix")

    def propose(self, ctx):
        return [(d.proposal, d) for d in DE.approved(ctx.result)
                if d.proposal.action not in ("repair", "clean") and d.proposal.source != "refmatch"]


def merged_recipe(result):
    """All approved decisions (Doctor + Reference) -> one doctor.apply_fixes recipe."""
    tmp = SmartResult(result.path, "auto")
    tmp.decisions = [d for d in DE.approved(result) if d.proposal.action not in ("repair", "clean")]
    return tmp.to_recipe(statuses=("needs_action", "corrected"))


class MRefMatch(Step):
    id, label, phase, deps = "refmatch", "auto_st_refmatch", "tone", ("analyze", "doctor_fix")

    def applies(self, ctx):
        if not ctx.constraints.required.get("reference"):
            return False, "auto_m_no_ref"
        return True, ""

    def propose(self, ctx):
        res = ctx.result
        ref = ctx.constraints.required["reference"]
        style = ctx.constraints.preset
        character = DE.CHARACTER.get(style or "", None)
        src_p, ref_p = RM.profile(ctx.path), RM.profile(ref)
        c = RM.compare(src_p, ref_p)
        pl = RM.plan(src_p, ref_p, character, c)
        ctx.meta["ref_plan"] = dict(conf=pl["conf"], notes=[list(n) for n in pl["notes"]], cmp=dict(
            zones=c.get("zones"), lufs=c.get("lufs"), lra=c.get("lra"), crest=c.get("crest")))
        doc_dirs = {d.proposal.zone: np.sign(d.applied_amount if d.applied_amount is not None else d.proposal.amount)
                    for d in DE.approved(res) if d.proposal.action == "eq" and d.proposal.source != "refmatch"}
        out = []
        for kind, k, val, _why in pl["notes"]:
            if kind != "eq":
                continue
            typ, f0, q, _gmax = ZONE_F[k]
            p = res.propose("eq", "refmatch", amount=float(val), zone=k, freq=float(f0), q=float(q),
                            confidence=float(pl["conf"]), finding="ref_" + k, reason="dec_ref")
            if doc_dirs.get(k) == np.sign(val):                 # the Doctor already fixes this zone this way
                res.decide(p, "skipped", "auto_ref_same_zone")
                continue
            out.append((p, None))
        if pl["glue"]:
            p = res.propose("glue", "refmatch", amount=float(pl["glue"][1]), params=list(pl["glue"]),
                            confidence=float(pl["conf"]), finding="ref_dyn", reason="dec_ref_glue")
            out.append((p, None))
        if pl["width"]:
            p = res.propose("width", "refmatch", amount=float(pl["width"]), confidence=float(pl["conf"]),
                            finding="ref_width", reason="dec_ref_width")
            out.append((p, None))
        if not out:
            ctx.meta["ref_nothing"] = True
        return out

    def run(self, ctx, approved):
        fx = merged_recipe(ctx.result)                  # Doctor + Reference together, from the ORIGINAL
        return D.apply_fixes(np.asarray(ctx.x, dtype=np.float32), ctx.fs, fx, ctx.meta.get("name", "")) if fx else None


class MLoudness(Step):
    id, label, phase, deps = "loudness", "auto_st_loudness", "dynamics", ("analyze",)

    def applies(self, ctx):
        return False, "auto_m_loud_by_export"


class MExportQC(Step):
    id, label, phase, deps = "export_qc", "auto_st_export_qc", "qc", ("analyze",)

    def applies(self, ctx):
        return False, "auto_no_export"


STEPS = (MAnalyze(), MDoctor(), MRefMatch(), MLoudness(), MExportQC())


def constraints_for(style, target, manual_lufs=None, mode=None, reference=None, formats=None, wav_quality=None,
                    meta=None, one_file=None, gap=None, xfade=None, codec=None, intensity=None):
    req = dict(preset=style, style=style, target=target, manual_lufs=manual_lufs if target == "manual" else None,
               mode=mode, reference=reference, formats=list(formats) if formats else None, wav_quality=wav_quality,
               meta=meta, one_file=one_file, gap=gap, xfade=xfade, codec=codec)
    return UserConstraints(required=req, preferences=dict(intensity=intensity) if intensity is not None else {})


def loudness_check(y, fs, target, manual=None):
    """What reaching the user's target means for this audio (the export does it; nothing is changed here)."""
    lufs = float(dsp.integrated_lufs(y, fs))
    tp = float(dsp.true_peak_db(y))
    tgt = float(N.target_value(target, manual))
    ceil = float(N.ceiling(target, manual))
    gain = tgt - lufs
    over = tp + gain - ceil
    return dict(lufs=round(lufs, 2), tp=round(tp, 2), target=round(tgt, 1), ceiling=round(ceil, 1), gain=round(gain, 2),
                limiter_db=round(max(0.0, over), 2), lra=round(float(dsp.loudness_range(y, fs)), 2),
                conflict=over > 3.0)


def _corr(y):
    y = np.asarray(y, dtype=np.float64)
    if y.ndim < 2 or y.shape[1] < 2 or np.std(y[:, 0]) < 1e-9 or np.std(y[:, 1]) < 1e-9:
        return 1.0
    return float(np.corrcoef(y[::4, 0], y[::4, 1])[0, 1])


def _width_db(y):
    y = np.asarray(y, dtype=np.float64)
    if y.ndim < 2 or y.shape[1] < 2:
        return -99.0
    m, s = (y[:, 0] + y[:, 1]) / 2, (y[:, 0] - y[:, 1]) / 2
    return float(10 * np.log10((np.mean(s ** 2) + 1e-12) / (np.mean(m ** 2) + 1e-12)))


def mix_checks(x, y, fs):
    """Before/after of the whole mix (reported; limits used by verify_mix)."""
    out = {}
    for k, a in (("before", x), ("after", y)):
        out[k] = dict(lufs=round(float(dsp.integrated_lufs(a, fs)), 2), tp=round(float(dsp.true_peak_db(a)), 2),
                      lra=round(float(dsp.loudness_range(a, fs)), 2), corr=round(_corr(a), 3),
                      width=round(_width_db(a), 2))
    return out


def run_track(path, style, target, manual_lufs=None, mode=None, reference=None, formats=None, wav_quality=None,
              meta=None, one_file=None, gap=None, xfade=None, codec=None, name="", source="import", album_char=None):
    """Pool job: one full mix through SMART AUTO. JSON-safe dict: summary, verify, recipe (merged, for
    doctor.fix_path on Accept), after (preview wav) or None, loudness check, mix checks, ref plan, source."""
    from ..profile import fingerprint
    cons = constraints_for(style, target, manual_lufs, mode, reference, formats, wav_quality, meta, one_file, gap,
                           xfade, codec)
    x, fs = load(path)
    out = E.analyze_signal(x, fs, path, style, album=True, scope="mauto")
    keep = album_char if isinstance(album_char, dict) else {k: "auto_album_character" for k in (album_char or ())}
    for d in out["result"].decisions:            # album level (stage 5): kept album sound / unknown intent
        if d.status == "needs_action" and d.proposal.action == "eq" and d.proposal.finding in keep:
            d.status, d.reason = "skipped", keep[d.proposal.finding]
    ctx = AutoContext(path, x, fs, cons, out=out, meta=dict(name=name))
    run = RN.AutomationRun("auto", path, cons, fingerprint(path))
    run.prepare(ctx, STEPS)
    y = run.execute(ctx, STEPS, ctx_kind="mix")
    s = run.summary()
    rec = merged_recipe(run.result) if y is not None else {}
    pieces = []                                    # ASSISTED: each approved operation as its own recipe piece
    for it in run.items:
        for i in it.decisions:
            d = run.result.decisions[i]
            if d.status != "needs_action":
                continue
            tmp = SmartResult(path, "auto")
            tmp.decisions = [d]
            pieces.append(dict(op=len(pieces), step=it.step, action=d.proposal.action, zone=d.proposal.zone,
                               finding=d.proposal.finding,
                               amount=d.applied_amount if d.applied_amount is not None else d.proposal.amount,
                               recipe=tmp.to_recipe(statuses=("needs_action",))))
    after = None
    if y is not None:                              # the Doctor's own cache copy: Accept (fix_path) reuses it as is
        import os
        from ...common import atomic_write
        after = D.fix_out_path(path, rec)
        if not os.path.exists(after):
            os.makedirs(os.path.dirname(after), exist_ok=True)
            atomic_write(after, np.asarray(y, dtype=np.float32), fs, "FLOAT")
    final = y if y is not None else x
    return dict(name=name, path=path, source=source, run_id=run.run_id, summary=s, verify=run.verify, recipe=rec,
                pieces=pieces if y is not None else [],
                after=after, loud=loudness_check(final, fs, target, manual_lufs),
                checks=mix_checks(x, final, fs), ref=ctx.meta.get("ref_plan"), seconds=round(len(x) / fs, 1),
                lufs_before=round(float(dsp.integrated_lufs(x, fs)), 2),
                lufs_after=round(float(dsp.integrated_lufs(y, fs)), 2) if y is not None else None)


TONE_KEYS = ("bass", "mud", "thin", "bright", "dull", "harsh", "boxy", "air", "sub")


def album_scan(path, style):
    """Pool job, pass 1 of the album: Doctor tonal findings that need action (key, sign) + level/dynamics.
    One decode, nothing rendered."""
    x, fs = load(path)
    out = E.analyze_signal(x, fs, path, style, album=True, scope="mscan")
    res = out["result"]
    tone = {}
    for d in res.decisions:
        if d.proposal.action == "eq" and d.proposal.source == "doctor" and d.status == "needs_action":
            tone[d.proposal.finding] = 1 if d.proposal.amount > 0 else -1
    return dict(path=path, tone=tone, lufs=round(float(dsp.integrated_lufs(x, fs)), 2),
                lra=round(float(dsp.loudness_range(x, fs)), 2), tp=round(float(dsp.true_peak_db(x)), 2),
                seconds=round(len(x) / fs, 1), material=out["material"])


def ref_tone_keys(ref_path):
    """Pool job: the Doctor's tonal findings of the USER'S reference (any severity). Doctor keys carry their
    direction (bass = too much bass, thin = too little, bright / dull …), so the same key = the same tilt."""
    f = D.check_path(ref_path, "album")[1]
    return sorted({d["key"] for d in f if d["key"] in TONE_KEYS and d["sev"] in ("fix", "warn", "info")})


def album_character(scans, ref_keys=None, share=0.75, min_songs=3):
    """The same tonal correction wanted by most songs (≥ 75 %, at least 3, same direction). The measurements alone
    cannot tell an intended album sound from a shared fault, so the decision rests on real evidence only:
      character – the user's reference has the same tilt -> the intended sound: kept
      problem   – a reference is chosen and does NOT have it -> a shared fault: corrected in every song
      uncertain – no reference -> intent unknown: kept (safe) and the report asks to listen
    -> {key: dict(kind, sign, n, total)}. A single odd song is never part of this (corrected on its own)."""
    ok = [s for s in scans if s and not s.get("error")]
    if len(ok) < min_songs:
        return {}
    out = {}
    for k in {k for s in ok for k in s["tone"]}:
        for sign in (1, -1):
            n = sum(1 for s in ok if s["tone"].get(k) == sign)
            if n >= max(min_songs, share * len(ok)):
                kind = "uncertain" if ref_keys is None else ("character" if k in ref_keys else "problem")
                out[k] = dict(kind=kind, sign=sign, n=n, total=len(ok))
    return out


def album_keep(character):
    """Keys whose correction is skipped in pass 2 (character or uncertain) -> {key: reason}."""
    return {k: ("auto_album_character" if v["kind"] == "character" else "auto_album_uncertain")
            for k, v in (character or {}).items() if v["kind"] in ("character", "uncertain")}


def album_consistency(rows):
    """rows: [dict(name, before{lufs,lra,tp}, after{…})] in album order -> spread of level / dynamics and the
    largest jump between neighbouring songs, before and after (before export normalisation)."""
    def stats(side):
        v = [r[side] for r in rows if r.get(side)]
        if not v:
            return {}
        lu = [x["lufs"] for x in v]
        lr = [x["lra"] for x in v]
        jumps = [abs(a - b) for a, b in zip(lu, lu[1:])]
        return dict(lufs_spread=round(max(lu) - min(lu), 2), lra_spread=round(max(lr) - min(lr), 2),
                    max_jump=round(max(jumps), 2) if jumps else 0.0)
    return dict(before=stats("before"), after=stats("after"))


def join_pieces(pieces):
    """Recipe pieces of the approved operations -> one doctor.apply_fixes recipe."""
    out = {}
    for p in pieces:
        for k, v in p["recipe"].items():
            if k == "eq":
                out.setdefault("eq", []).extend(v)
            else:
                out[k] = v
    return out


def render_choice(path, recipe, name=""):
    """Pool job (SMART ASSISTED): exactly the approved operations -> Doctor cache copy + full-mix verification.
    A worse result is not offered (after = None)."""
    import os
    from ...common import atomic_write
    from . import verify as VF
    x, fs = load(path)
    if not recipe:
        return dict(after=None, verify=dict(status="verified", reason="auto_v_unchanged"), recipe={})
    y = D.apply_fixes(np.asarray(x, dtype=np.float32), fs, recipe, name)
    v = VF.compare_mix(x, y, fs, None)
    if v["status"] == "rejected":
        return dict(after=None, verify=v, recipe={}, checks=mix_checks(x, x, fs))
    after = D.fix_out_path(path, recipe)
    if not os.path.exists(after):
        os.makedirs(os.path.dirname(after), exist_ok=True)
        atomic_write(after, np.asarray(y, dtype=np.float32), fs, "FLOAT")
    return dict(after=after, verify=v, recipe=recipe, lufs_after=round(float(dsp.integrated_lufs(y, fs)), 2))
