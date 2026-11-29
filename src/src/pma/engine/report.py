"""SMART REPORT (0.26): one standard for every Smart feature (Smart Vocal, Cleanup, Repair, Batch, Export check,
Project Assistant). A report is a plain dict:

  title, context, subject, status ('done' | 'unchanged' | 'nothing' | 'partial' | 'error'),
  score (int | None), score_items [(label, -points)], confidence ('high' | 'medium' | 'low', reason),
  verdict, diagnostics [dict(label, state, note)], actions [dict(text, kind)], result [dict(label, before, after)],
  recommendation dict(level 'ok' | 'attention' | 'problem', text), tech [lines], history (str | None)

  diagnostic state: 'good' | 'light' | 'fix' | 'bad' | 'none' (not detected) | 'na' (not measured)
  action kind:      'fixed' (corrected) | 'kept' (left unchanged on purpose) | 'failed' (could not be corrected
                    safely) | 'info'

Honesty rules (see the user's spec): the report follows the real result – nothing found -> it says so and that the
material was left as is; detecting is not fixing (kinds above); the score exists only where something is measured,
it is 100 minus listed penalties (shown under technical details); a re-run on unchanged material is reported as
'unchanged', not as new work. `tr` is passed in, so the module has no GTK dependency (tested without a display)."""

import numpy as np

PENALTY = {"good": 0, "none": 0, "na": 0, "light": 4, "fix": 10, "bad": 20}


def score_of(diags, tr):
    items = [(d["label"], -PENALTY[d["state"]]) for d in diags if PENALTY.get(d["state"])]
    return max(0, 100 + sum(p for _l, p in items)), items


def verdict_of(score, tr):
    if score is None:
        return ""
    if score >= 90:
        return tr("rp_v_great")
    if score >= 75:
        return tr("rp_v_good")
    if score >= 55:
        return tr("rp_v_work")
    return tr("rp_v_poor")


def finish(r, tr, scored=True):
    """Fills score / verdict / recommendation defaults from the diagnostics and actions."""
    if scored and r.get("diagnostics"):
        r["score"], r["score_items"] = score_of(r["diagnostics"], tr)
    else:
        r.setdefault("score", None)
        r.setdefault("score_items", [])
    r.setdefault("verdict", verdict_of(r["score"], tr))
    if "recommendation" not in r:
        failed = any(a["kind"] == "failed" for a in r.get("actions", []))
        bad = any(d["state"] == "bad" for d in r.get("diagnostics", []))
        if r.get("status") == "error":
            r["recommendation"] = dict(level="problem", text=tr("rp_rec_error"))
        elif failed or bad:
            r["recommendation"] = dict(level="attention", text=tr("rp_rec_attention"))
        else:
            r["recommendation"] = dict(level="ok", text=tr("rp_rec_ok"))
    if r.get("modifies") and r.get("status") in ("done", "nothing") and \
            not any(a["kind"] == "fixed" for a in r.get("actions", [])):
        r["status"] = "nothing"                     # real result: nothing was changed – say so, do not pretend
        problems = any(d["state"] in ("fix", "bad") for d in r.get("diagnostics", []))
        if not any(a["kind"] == "kept" and a.get("all") for a in r.get("actions", [])):
            r.setdefault("actions", []).insert(0, dict(text=tr("rp_nothing_kept" if problems else "rp_nothing_ok"),
                                                       kind="kept", all=True))
    r.setdefault("tech", [])
    if r.get("score_items"):
        r["tech"] = [tr("rp_score_how")] + [f"  {lab}: {p}" for lab, p in r["score_items"]] + [""] + r["tech"]
    return r


def _st(dev, dead, fix_at=None):
    """State of a measured deviation (dB) against the same dead-band Smart uses for its decisions."""
    d = abs(dev)
    if d <= dead:
        return "good"
    if d <= (fix_at or dead * 2):
        return "light"
    if d <= (fix_at or dead * 2) * 2:
        return "fix"
    return "bad"


# ------------------------------------------------------------------ Smart Vocal Processing 0.23
def vocal_smart(d, tr, history=None):
    """d = smart_report_data() result (engine/smart.py measures, this only words it)."""
    from . import smart as SM
    a, notes = d["a"], d["notes"]
    r = dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_vocal"), subject=d["name"], status="done", history=history, modifies=True)
    if a.get("silent"):
        r.update(status="error", diagnostics=[], actions=[], result=[],
                 recommendation=dict(level="problem", text=tr("rp_v_silent")))
        return finish(r, tr, scored=False)
    dg = []
    tone = max((abs(a["low"] - SM.LOW_REF) - SM.EQ_DEADBAND if a["low"] > SM.LOW_REF else 0),
               abs(a["mud"] - SM.MUD_REF) - SM.EQ_DEADBAND, abs(a["harsh"] - SM.HARSH_REF) - SM.EQ_DEADBAND,
               abs(a["air"] - SM.AIR_REF) - SM.EQ_DEADBAND, 0)
    dg.append(dict(label=tr("rp_d_tone"), state=_st(tone, 0.0, 2.0), note=""))
    dg.append(dict(label=tr("rp_d_sib"), state=_st(max(0.0, a["sib"] - SM.SIB_REF), 4.0, 8.0), note=""))
    dg.append(dict(label=tr("rp_d_dyn"), state=_st(max(0.0, -(a["crest"] - SM.CREST_REF) - 3, a["lra"] - 10), 0.0, 3.0),
                   note=""))
    clips = a.get("clip_runs", 0)
    dg.append(dict(label=tr("rp_d_clip"), state="none" if clips == 0 else ("light" if clips < 20 else "fix"
                   if clips < 200 else "bad"), note=tr("rp_n_clips", n=clips) if clips else ""))
    dg.append(dict(label=tr("rp_d_stereo"), state="fix" if a.get("corr", 1) < -0.3 else "good", note=""))
    dg.append(dict(label=tr("rp_d_noise"), state=_st(max(0.0, a["noise"] + 45), 0.0, 10.0), note=""))
    r["diagnostics"] = dg
    acts = []
    kinds = {"low-cut": "rp_a_lowcut", "mud": "rp_a_mud", "presence": "rp_a_presence", "air": "rp_a_air",
             "de-esser": "rp_a_deess", "comp": "rp_a_comp", "saturation": "rp_a_sat"}
    for n in notes:
        k = next((v for k_, v in kinds.items() if n.startswith(k_)), None)
        acts.append(dict(text=tr(k) if k else n, kind="fixed", tech=n))
    if clips:
        acts.append(dict(text=tr("rp_a_clips", n=clips), kind="fixed"))
    if a.get("corr", 1) < -0.3:
        acts.append(dict(text=tr("rp_a_polarity"), kind="fixed"))
    for lab, st in ((tr("rp_d_tone"), dg[0]["state"]), (tr("rp_d_sib"), dg[1]["state"])):
        if st == "good":
            acts.append(dict(text=tr("rp_a_kept", what=lab.lower()), kind="kept"))
    acts.append(dict(text=tr("rp_a_endings"), kind="kept"))
    if d.get("smart_off"):
        acts = [dict(text=tr("rp_a_smart_off"), kind="kept", all=True)]
    r["actions"] = acts
    r["result"] = [dict(label=tr("rp_r_loud"), before=f"{d['before']['lufs']:.1f} LUFS", after=f"{d['after']['lufs']:.1f} LUFS"),
                   dict(label=tr("rp_r_peak"), before=f"{d['before']['tp']:+.1f} dBTP", after=f"{d['after']['tp']:+.1f} dBTP")]
    conf = ("high", "")
    if d.get("seconds", 99) < 15:
        conf = ("medium", tr("rp_c_short"))
    if a.get("f0_low", 0) == 0:
        conf = ("medium", tr("rp_c_pitch"))
    r["confidence"] = conf
    r["tech"] = [tr("rp_t_preset", p=d["preset"]), SM.summary(a)] + [f"  {n}" for n in notes]
    if any(x["state"] in ("fix", "bad") for x in dg if x["label"] in (tr("rp_d_clip"),)) and clips >= 200:
        r["recommendation"] = dict(level="attention", text=tr("rp_rec_rerecord"))
    return finish(r, tr)


# ------------------------------------------------------------------ Smart Cleanup + Smart Repair
def cleanup_repair(name, r, tr, history=None):
    """r = one track's result from VocalPage.smart_clean (repair list, op, clean dict, already, error)."""
    rep = dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_clean"), subject=name, status="done", history=history, modifies=True)
    if r.get("error"):
        rep.update(status="error", diagnostics=[], actions=[dict(text=tr("sc_error"), kind="failed")], result=[])
        return finish(rep, tr, scored=False)
    fixed, kept_bad = {}, {}
    for x in r.get("repair") or []:
        (fixed if x["fixed"] else kept_bad).setdefault(x["kind"], []).append(x)
    n = lambda d, k: sum(x["n"] for x in d.get(k, []))  # noqa: E731
    dg = []
    if "repair" in r:
        clicks = n(fixed, "click") + n(kept_bad, "click")
        dg.append(dict(label=tr("rp_d_clicks"), state="none" if not clicks else ("light" if not n(kept_bad, "click")
                       else "fix"), note=tr("rp_n_count", n=clicks) if clicks else ""))
        clip = n(fixed, "clip") + n(kept_bad, "clip_long")
        dg.append(dict(label=tr("rp_d_clip"), state="none" if not clip else ("light" if not n(kept_bad, "clip_long")
                       else "bad"), note=tr("rp_n_count", n=clip) if clip else ""))
        dist = n(kept_bad, "crackle") + n(kept_bad, "dropout")
        dg.append(dict(label=tr("rp_d_disturb"), state="none" if not dist else "fix",
                       note=tr("rp_n_count", n=dist) if dist else ""))
    c = r.get("clean")
    if c is not None:
        quiet = "clean_pauses" in c["notes"]
        noisy = "low_contrast" in c["notes"]
        dg.append(dict(label=tr("rp_d_pauses"), state="na" if noisy else ("good" if quiet or not r.get("op") else "light"),
                       note=tr("rp_n_noisy") if noisy else ""))
    rep["diagnostics"] = dg
    acts = []
    for k, xs in fixed.items():
        acts.append(dict(text=tr("rp_a_fixed_" + k, n=sum(x["n"] for x in xs)), kind="fixed"))
    op = r.get("op")
    if op:
        if op[1] > 0:
            acts.append(dict(text=tr("sc_head", s=op[1]), kind="fixed"))
        if c and op[2] < c["dur"]:
            acts.append(dict(text=tr("sc_tail", s=c["dur"] - op[2]), kind="fixed"))
        if op[3]:
            acts.append(dict(text=tr("sc_gaps", n=len(op[3])), kind="fixed"))
        acts.append(dict(text=tr("rp_a_breaths"), kind="kept"))
    elif r.get("already"):
        acts.append(dict(text=tr("sc_already"), kind="kept"))
    elif c is not None:
        acts.append(dict(text=tr("sc_clean_" + ("quiet" if "clean_pauses" in c["notes"] else "noisy"
                                                 if "low_contrast" in c["notes"] else "none")), kind="kept"))
    for x in [x for xs in kept_bad.values() for x in xs][:12]:
        acts.append(dict(text=f"{int(x['t'] // 60)}:{x['t'] % 60:04.1f} – {tr('sc_warn_' + x['kind'])}", kind="failed"))
    rep["actions"] = acts
    rep["result"] = []
    if c is not None:
        rep["result"].append(dict(label=tr("rp_r_muted"), before="0.0 s",
                                  after=f"{(op[1] + max(0.0, c['dur'] - op[2]) + sum(b - a for a, b in op[3])) if op else 0:.1f} s"))
    rep["result"].append(dict(label=tr("rp_r_fixed"), before="–", after=str(sum(x["n"] for xs in fixed.values() for x in xs))))
    rep["confidence"] = ("medium", tr("rp_n_noisy")) if c and "low_contrast" in c["notes"] else ("high", "")
    rep["tech"] = [f"{x['t']:.3f} s  {x['kind']}  {'fixed' if x['fixed'] else 'left'}  ×{x['n']}"
                   for x in r.get("repair") or []][:40]
    if op:
        rep["tech"].append(f"clean: head {op[1]} s, tail {op[2]} s, pauses {op[3]}")
    if kept_bad:
        rep["recommendation"] = dict(level="attention", text=tr("rp_rec_listen"))
    return finish(rep, tr)


# ------------------------------------------------------------------ Smart Batch (one file)
def batch_file(res, tr):
    r = dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_batch"), subject=res["name"], status="done", modifies=True)
    if res["status"] != "ok":
        r.update(status="error", diagnostics=[], result=[],
                 actions=[dict(text=tr("sb_skipped") + " – " + str(res.get("error")), kind="failed")])
        return finish(r, tr, scored=False)
    kind = tr("sb_kind_" + res["kind"]) if res.get("kind") else tr("sb_kind_track")
    acts = [dict(text=tr("rp_a_kind", kind=kind, preset=tr("vp_" + res["preset"])), kind="info")]
    sub = cleanup_repair(res["name"], dict(repair=res.get("repair") or [], clean=res.get("clean") and
                                           dict(res["clean"], dur=0), op=None), tr)
    dg = [d for d in sub["diagnostics"] if d["label"] != tr("rp_d_pauses")]
    fixed = sum(x["n"] for x in res.get("repair") or [] if x["fixed"])
    if fixed:
        acts.append(dict(text=tr("sb_fixed", n=fixed), kind="fixed"))
    c = res.get("clean")
    if c and (c["head"] or c["tail_cut"] or c["gaps"]):
        acts.append(dict(text=tr("sb_cleaned", head=c["head"], tail=c["tail_cut"], gaps=c["gaps"]), kind="fixed"))
    if res.get("kind") == "other":
        acts.append(dict(text=tr("rp_a_other"), kind="kept"))
    for x in [x for x in res.get("repair") or [] if not x["fixed"]][:8]:
        acts.append(dict(text=f"{int(x['t'] // 60)}:{x['t'] % 60:04.1f} – {tr('sc_warn_' + x['kind'])}", kind="failed"))
    r.update(diagnostics=dg, actions=acts,
             result=[dict(label=tr("rp_r_loud"), before=f"{res.get('lufs_in', 0):.1f} LUFS", after=f"{res['lufs']:.1f} LUFS"),
                     dict(label=tr("rp_r_peak"), before="", after=f"{res['tp']:+.1f} dBTP")],
             confidence=("high", ""), tech=[f"{k}: {v}" for k, v in (res.get("details") or {}).items()] +
             [f"→ {res['out']}"])
    return finish(r, tr)


# ------------------------------------------------------------------ Smart Export & Quality Check
def export_check(found, tr, phase="pre", lines=None):
    title = "SMART EXPORT REPORT"
    r = dict(title=title, context=tr("rp_ctx_pre" if phase == "pre" else "rp_ctx_post"), subject="", status="done")
    groups = {}
    for f in found:
        if f["sev"] == "ok":
            continue
        groups.setdefault(GROUP.get(f["key"], "other"), []).append(f)
    st = {"warn": "fix", "fix": "light", "info": "good"}
    dg = []
    for g in (GROUPS_PRE if phase == "pre" else GROUPS_POST):
        fs = groups.get(g, [])
        worst = "good" if not fs else max((st[f["sev"]] for f in fs), key=lambda s: PENALTY[s])
        dg.append(dict(label=tr("rp_g_" + g), state=worst if fs else ("none" if g in ("over", "files") else "good"),
                       note=tr("rp_n_count", n=len(fs)) if fs and worst != "good" else ""))
    acts = []
    for f in found:
        a = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in f["args"].items()}
        who = f"{f['track']}: " if f["track"] else ""
        text = who + tr("qc_" + f["key"], **a)
        hint = tr("qch_" + f["key"])
        if hint != "qch_" + f["key"]:
            text += " — " + hint
        kind = {"ok": "info", "info": "kept", "fix": "fixed" if f["args"].get("done") or f["key"] == "src_over" else "info",
                "warn": "failed"}[f["sev"]]
        if f["sev"] == "fix" and not f["args"].get("done"):
            kind = "info"
        acts.append(dict(text=text, kind=kind))
    r.update(diagnostics=dg, actions=acts, result=[], confidence=("high", ""), tech=lines or [])
    warn = sum(1 for f in found if f["sev"] == "warn")
    fix = sum(1 for f in found if f["sev"] == "fix" and f.get("fix"))
    if warn:
        r["recommendation"] = dict(level="attention", text=tr("rp_rec_pre_warn" if phase == "pre" else "rp_rec_post_warn", n=warn))
    elif fix:
        r["recommendation"] = dict(level="attention", text=tr("rp_rec_pre_fix"))
    else:
        r["recommendation"] = dict(level="ok", text=tr("rp_rec_pre_ok" if phase == "pre" else "rp_rec_post_ok"))
    r["status"] = "done"
    return finish(r, tr)


GROUP = {"src_lossy": "source", "src_low_rate": "source", "src_resample": "source", "src_low_bits": "source",
         "src_mono": "source", "src_multich": "source", "unreadable": "source", "silent": "source",
         "short": "length", "lead_silence": "length", "tail_silence": "length", "cd_too_long": "length",
         "src_over": "over", "will_squash": "level", "low_lra": "level", "high_lra": "level",
         "cd_needs_16": "profile", "apple_24": "profile", "apple_mp3": "profile",
         "no_tags": "meta", "no_cover": "meta", "cover_small": "meta", "cover_square": "meta",
         "dup_names": "files", "out_exists": "files",
         "post_missing": "files", "post_undecodable": "files", "post_format": "format", "post_bitrate": "format",
         "post_channels": "format", "post_length": "complete", "post_tp": "level", "post_lufs": "level",
         "post_tags": "meta", "post_cover": "meta", "cue_missing": "complete", "cue_ref": "complete", "cue_tracks": "complete"}
GROUPS_PRE = ("source", "length", "over", "level", "profile", "meta", "files")
GROUPS_POST = ("files", "format", "level", "complete", "meta")


# ------------------------------------------------------------------ Smart Project Assistant
def project(recs, tr):
    r = dict(title="SMART PROJECT REPORT", context=tr("rp_ctx_project"), subject="", status="done", score=None)
    area_state = {}
    for x in recs:
        s = {"error": "bad", "warn": "fix", "todo": "light", "info": "good", "ok": "good"}[x["sev"]]
        a = x["area"]
        if PENALTY[s] >= PENALTY.get(area_state.get(a, "good"), 0):
            area_state[a] = s
    r["diagnostics"] = [dict(label=tr("rp_area_" + a), state=s, note="") for a, s in area_state.items()]
    r["actions"] = [dict(text=tr(x["key"], **{k: (round(v, 1) if isinstance(v, float) else v)
                                               for k, v in x["args"].items()}),
                         kind={"error": "failed", "warn": "failed", "todo": "info", "info": "info", "ok": "fixed"}[x["sev"]])
                    for x in recs]
    r["result"] = []
    open_ = sum(1 for x in recs if x["sev"] in ("error", "warn", "todo"))
    r["recommendation"] = dict(level="ok" if not open_ else ("problem" if any(x["sev"] == "error" for x in recs)
                                                              else "attention"),
                               text=tr("as_all_done") if not open_ else tr("rp_rec_project", n=open_))
    r["confidence"] = ("high", "")
    r["verdict"] = tr("rp_v_project", n=open_)
    return finish(r, tr, scored=False)


# ------------------------------------------------------------------ cleanup (what will be deleted)
def size_of(path):
    import os
    if os.path.isfile(path):
        return os.path.getsize(path)
    return sum(os.path.getsize(os.path.join(d, f)) for d, _n, fs in os.walk(path) for f in fs) if os.path.isdir(path) else 0


def cleanup_item(path, how, label=""):
    """how: 'cache' (working copy, deleted – can always be recreated) | 'trash' (a file you can see -> system trash)."""
    import os
    return dict(path=path, how=how, label=label or os.path.basename(path), size=size_of(path))


def mb(n):
    return f"{n / 1024 / 1024:.0f} MB" if n >= 1024 * 1024 else f"{n / 1024:.0f} kB"


# ------------------------------------------------------------------ Analyze all vocals -> plan -> Apply
def vocal_plan(name, smart, clean, doctor, tr):
    """One vocal, analysis only (nothing changed yet): Smart Vocal (already active through the preset),
    planned Repair + Cleanup, Mastering Doctor diagnosis. Planned changes have kind 'plan'."""
    base = vocal_smart(smart, tr) if smart and not smart.get("error") else None
    cr = cleanup_repair(name, dict(clean, op=clean.get("op")), tr) if clean else None
    r = dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_plan"), subject=name, status="analysis", includable=True)
    dg = (base["diagnostics"] if base else []) + \
        [d for d in (cr["diagnostics"] if cr else []) if d["label"] not in (tr("rp_d_clip"),)]
    if doctor is not None:
        warn = [f for f in doctor if f["sev"] in ("warn", "fix")]
        dg.append(dict(label=tr("rp_d_doctor"), state="good" if not warn else ("light" if len(warn) < 2 else "fix"),
                       note=tr("rp_n_count", n=len(warn)) if warn else ""))
    acts = []
    if base:
        sm = [a for a in base["actions"] if a["kind"] == "fixed"]
        if smart.get("smart_off"):
            acts.append(dict(text=tr("rp_a_smart_off"), kind="kept"))
        elif sm:
            acts.append(dict(text=tr("rp_a_smart_active", n=len(sm)), kind="fixed"))
    if cr:
        for a in cr["actions"]:
            if a["kind"] == "fixed":
                acts.append(dict(a, kind="plan"))
            elif not a.get("all"):
                acts.append(a)
    if not any(a["kind"] == "plan" for a in acts):
        acts.insert(0, dict(text=tr("rp_plan_nothing"), kind="kept", all=True))
    r["diagnostics"] = dg
    r["actions"] = acts
    r["result"] = (base["result"] if base else []) + [x for x in (cr["result"] if cr else []) if x["label"] == tr("rp_r_muted")]
    for x in r["result"]:
        if x["label"] == tr("rp_r_muted"):
            x["after"] = x["after"] + " " + tr("rp_after_apply")
    r["confidence"] = (base or {}).get("confidence", ("high", ""))
    r["tech"] = (base["tech"] if base else []) + (cr["tech"] if cr else [])
    failed = any(a["kind"] == "failed" for a in acts)
    planned = sum(1 for a in acts if a["kind"] == "plan")
    r["planned"] = planned
    r["recommendation"] = dict(level="attention" if failed else "ok",
                               text=(tr("rp_rec_plan", n=planned) if planned else tr("rp_rec_plan_none")) +
                               (" " + tr("rp_rec_listen") if failed else ""))
    return finish(r, tr)


def plan_summary(reps, tr, cleanup=None):
    """First page of the analyze-all report: one row per vocal, totals, Apply for all."""
    r = dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_plan_all"), subject=tr("rp_summary"), status="analysis",
             score=None)
    dg = []
    for x in reps:
        worst = max((d["state"] for d in x["diagnostics"]), key=lambda s: PENALTY[s], default="good")
        note = (f"{x['score']}/100 · " if x.get("score") is not None else "") + tr("rp_n_planned", n=x.get("planned", 0))
        dg.append(dict(label=x["subject"], state=worst, note=note))
    n_plan = sum(1 for x in reps if x.get("planned"))
    total = sum(x.get("planned", 0) for x in reps)
    acts = [dict(text=tr("rp_sum_plan", v=n_plan, n=total), kind="plan" if total else "kept")]
    fails = sum(1 for x in reps for a in x["actions"] if a["kind"] == "failed")
    if fails:
        acts.append(dict(text=tr("rp_sum_listen", n=fails), kind="failed"))
    acts.append(dict(text=tr("rp_sum_smart"), kind="info"))
    scores = [x["score"] for x in reps if x.get("score") is not None]
    r.update(diagnostics=dg, actions=acts, result=[], tech=[f"{x['subject']}: {x.get('score')}" for x in reps],
             verdict=tr("rp_sum_verdict", n=len(reps), lo=min(scores) if scores else 0, hi=max(scores) if scores else 0)
             if scores else "", cleanup=cleanup)
    r["recommendation"] = dict(level="attention" if fails else "ok",
                               text=tr("rp_rec_apply_all", n=n_plan) if n_plan else tr("rp_rec_plan_none"))
    return finish(r, tr, scored=False)


# ------------------------------------------------------------------ Smart Reference Matching 0.27
_SIG_STATE = {"none": "good", "minor": "light", "notable": "fix", "major": "bad"}


def reference_analysis(name, src, ref, c, tr, ref_name="", error=None):
    """Analysis-only report: measurements of the song and the reference (separately), the loudness-matched
    differences with their significance, the confidence and what could not be compared. Nothing is changed."""
    r = dict(title="SMART REFERENCE REPORT", context=tr("rm_ctx", ref=ref_name), subject=name, status="nothing",
             modifies=False)
    if ref:
        r.update(intro=ref_intro(ref, tr), intro_title=tr("rm_h_ref_info"), heads=dict(found="rm_h_analysis"))
    if error:
        r.update(status="error", diagnostics=[], result=[],
                 actions=[dict(text=tr("rm_failed", e=str(error)[:120]), kind="failed")])
        return finish(r, tr, scored=False)
    dg = []
    for d in c["diffs"]:
        k = d["key"]
        lab = tr("rm_z_" + k) if d["group"] == "tone" else tr("rm_d_" + k)
        val = f"×{d['value']:.2f}" if d["unit"] == "×" else f"{d['value']:+.{2 if k == 'corr' else 1}f} {d['unit']}".rstrip()
        note = val + " · " + tr("rm_sig_" + d["sig"])
        if d.get("persist", 1.0) < 0.6 and abs(d["value"]) >= 1:
            note += " · " + tr("rm_unsteady")
        dg.append(dict(label=lab, state=_SIG_STATE[d["sig"]], note=note))
    acts = [dict(text=tr("rm_loud_note", d=c["loudness"]["offset"]), kind="info")]
    sec = c.get("sections")
    if sec:
        big = max(sec["loud"].items(), key=lambda kv: abs(kv[1]))
        acts.append(dict(text=tr("rm_sec_loud", zone=tr("rm_z_" + big[0]), d=big[1]), kind="info"))
        if sec.get("quiet"):
            bq = max(sec["quiet"].items(), key=lambda kv: abs(kv[1]))
            acts.append(dict(text=tr("rm_sec_quiet", zone=tr("rm_z_" + bq[0]), d=bq[1]), kind="info"))
    for u in c["uncomparable"]:
        acts.append(dict(text=tr("rm_u_" + u), kind="kept"))
    acts.append(dict(text=tr("rm_no_dsp"), kind="kept", all=True))
    conf = c["conf"]
    level = "high" if conf >= 0.75 else "medium" if conf >= 0.5 else "low"
    f = lambda v, u="": f"{v:.1f}{u}"  # noqa: E731
    res = [dict(label="LUFS (integrated)", before=f(src["lufs"]), after=f(ref["lufs"])),
           dict(label="LUFS short-term P10/P50/P95", before="/".join(f(v) for v in src["st_lufs"] or []),
                after="/".join(f(v) for v in ref["st_lufs"] or [])),
           dict(label="True Peak", before=f(src["tp"], " dBTP"), after=f(ref["tp"], " dBTP")),
           dict(label="LRA", before=f(src["lra"], " LU"), after=f(ref["lra"], " LU")),
           dict(label="Crest (PLR)", before=f(src["crest"], " dB"), after=f(ref["crest"], " dB")),
           dict(label=tr("rm_r_rate"), before=f"{src['fs']} Hz · {'mono' if src['mono'] else 'stereo'}",
                after=f"{ref['fs']} Hz · {'mono' if ref['mono'] else 'stereo'}"),
           dict(label=tr("rm_r_corr"), before=f"{src['corr']:+.2f}", after=f"{ref['corr']:+.2f}")]
    var = lambda a: f"{np.mean(list(a['variability'].values())):.1f} dB" if a.get("variability") else "—"  # noqa: E731
    res.append(dict(label=tr("rm_r_var"), before=var(src), after=var(ref)))
    r.update(diagnostics=dg, actions=acts, result=res, result_heads=(tr("rm_h_song"), tr("rm_h_ref")),
             confidence=(level, tr("rm_conf", c=int(conf * 100))),
             tech=[f"threshold {c['need']} dB, confidence {conf}",
                   "zones " + ", ".join(f"{k} {v:+.1f} (persist {c['persist'][k]:.2f})" for k, v in c["zones"].items()),
                   f"active {src['active']} s / ref {ref['active']} s, sections {len(src['segments'])} / {len(ref['segments'])}",
                   "uncomparable: " + (", ".join(c["uncomparable"]) or "-")])
    return finish(r, tr)


def _num(v, spec):
    from ..i18n import num
    return num(v, spec)


def ref_intro(ref, tr):
    """A. The Reference Track in plain words (technical values are in the technical details)."""
    import os
    dur = ref.get("seconds", 0)
    ext = os.path.splitext(ref.get("path", ""))[1].lstrip(".").upper() or "?"
    ch = "mono" if ref.get("mono") else "stereo"
    return [(tr("rm_i_file"), os.path.basename(ref.get("path", ""))),
            (tr("rm_i_len"), f"{int(dur // 60)}:{int(dur % 60):02d}"),
            (tr("rm_i_fmt"), f"{ext} · {_num(ref.get('fs', 0) / 1000, 'g')} kHz · {ch}"),
            (tr("rm_i_loud"), tr("rm_i_loud_v", lufs=ref["lufs"], tp=ref["tp"])),
            (tr("rm_i_dyn"), tr("rm_i_dyn_v", c=ref["crest"]))]


def similarity_of(c):
    """Qualitative similarity (not a quality score): from the count of notable/major tonal differences and the
    mean loudness-matched tonal difference. Documented thresholds: 0 notable & mean < 1 dB -> very close;
    <= 1 notable & mean < 2 dB -> close; otherwise clearly different."""
    n, d = _sig_n(c), _dist(c)
    return "very_close" if n == 0 and d < 1.0 else "close" if n <= 1 and d < 2.0 else "different"


def reference_match(name, res, ref, tr, ref_name="", listen=None):
    """One SMART REFERENCE REPORT: A reference, B analysis, C actions, D result, E recommendation.
    No 0-100 score: similarity is described qualitatively with the real differences."""
    r = dict(title="SMART REFERENCE REPORT", context=tr("rm4_ctx", ref=ref_name), subject=name, status="done",
             modifies=True, includable=bool(res.get("recipe")), intro=ref_intro(ref, tr),
             intro_title=tr("rm_h_ref_info"), score_title="rm_sim_title", heads=dict(found="rm_h_analysis", done="rm_h_actions"))
    if res.get("error"):
        r.update(status="error", diagnostics=[], result=[], includable=False,
                 actions=[dict(text=tr("rm_failed", e=str(res["error"])[:120]), kind="failed")],
                 recommendation=dict(level="problem", text=tr("rm_rec_failed")))
        return finish(r, tr, scored=False)
    c0, c1, p = res["cmp_before"], res["cmp_after"], res["plan"]
    done = bool(res["recipe"])
    # B. analysis (what the song sounds like next to the reference, loudness matched)
    dg = []
    for d0 in c0["diffs"]:
        d1 = next(d for d in c1["diffs"] if d["key"] == d0["key"])
        if d0["sig"] == "none" and d1["sig"] == "none" and d0["group"] != "tone":
            continue                                     # plain report: only what matters (all in tech details)
        k = d0["key"]
        lab = tr("rm_z_" + k) if d0["group"] == "tone" else tr("rm_d_" + k)
        txt = tr("rm_more" if d0["value"] > 0 else "rm_less") if d0["group"] == "tone" and abs(d0["value"]) >= 1 else ""
        if done and d1["value"] != d0["value"] and d0["group"] == "tone":
            txt += (" · " if txt else "") + tr("rm_after_diff", a=abs(d0["value"]), b=abs(d1["value"]))
        dg.append(dict(label=lab, state=_SIG_STATE[d1["sig"]], note=txt + (" · " if txt else "") + tr("rm_sig_" + d1["sig"])))
    lo = c0["loudness"]["offset"]
    dg.append(dict(label=tr("rm_d_loud"), state="good", note=tr("rm_loud_plain", d=abs(lo),
                                                                    w=tr("rm_louder" if lo > 0 else "rm_quieter"))))
    # C. actions
    acts = []
    gone = {ch[0] for lg in res["log"] for ch in lg["changes"] if ch[2] == 0.0}
    for kind, key, val, why in p["notes"]:
        if kind == "eq":
            final = next((g for _t, f0, g, _q in res["recipe"].get("eq", []) if f0 == RM_F0(key)), None)
            if final is None:
                acts.append(dict(text=tr("rm4_eq_dropped", zone=tr("rm_z_" + key), g=val), kind="failed"))
            else:
                acts.append(dict(text=tr("rm4_eq", zone=tr("rm_z_" + key), g=final, d=why) +
                                 (" " + tr("rm4_halved", g=val) if final != val else ""), kind="fixed"))
        elif kind == "glue":
            ok_ = "glue" not in gone and res["recipe"].get("glue")
            acts.append(dict(text=(tr("rm4_glue", r=res["recipe"]["glue"][1], d=why) + (" " + tr("rm4_halved_r", r=val) if res["recipe"]["glue"][1] != val else "")) if ok_ else tr("rm4_glue_dropped"),
                             kind="fixed" if ok_ else "failed"))
        elif kind == "width":
            ok_ = res["recipe"].get("width")
            acts.append(dict(text=tr("rm4_width", g=val) if ok_ else tr("rm4_width_dropped"),
                             kind="fixed" if ok_ else "failed"))
        elif kind == "info":
            continue                                    # loudness: shown in the analysis
        else:
            label = tr("rm_z_" + key) if key in c0["zones"] else tr("rm_k_" + key) if key != "all" else ""
            acts.append(dict(text=tr("rm_k_" + why, what=label, d=val), kind="kept"))
    if any(ch[0] == "revert" for lg in res["log"] for ch in lg["changes"]):
        acts.append(dict(text=tr("rm4_reverted"), kind="failed"))
    for u in c0["uncomparable"]:
        acts.append(dict(text=tr("rm_u_" + u), kind="info"))
    problems = _sig_n(c0) > 0
    if not done:
        acts.insert(0, dict(text=tr("rm4_none_needed" if not problems else "rm4_none_safe"), kind="kept", all=True))
    # D. result
    b, a = res["before"], res["after"]
    s0, s1 = similarity_of(c0), similarity_of(c1)
    better = done and (_dist(c1) < _dist(c0) - 0.05 or _sig_n(c1) < _sig_n(c0))
    q_bad = done and (b["crest"] - a["crest"] > 2.0 or a["corr"] < b["corr"] - 0.1 or a["tp"] > b["tp"] + 1.0)
    res_rows = [dict(label=tr("rm_r_sim"), before=tr("rm_s_" + s0), after=tr("rm_s_" + s1)),
                dict(label=tr("rm4_r_sig"), before=str(_sig_n(c0)), after=str(_sig_n(c1))),
                dict(label=tr("rm4_r_dist"), before=f"{_dist(c0):.1f} dB", after=f"{_dist(c1):.1f} dB"),
                dict(label=tr("rm_r_dyn"), before=f"{b['crest']:.1f} dB", after=f"{a['crest']:.1f} dB"),
                dict(label=tr("rm_r_mono"), before=f"{b['corr']:+.2f}", after=f"{a['corr']:+.2f}")]
    if done:
        acts.append(dict(text=tr("rm_better" if better else "rm_not_better"), kind="info"))
        acts.append(dict(text=tr("rm_q_bad" if q_bad else "rm_q_ok"), kind="failed" if q_bad else "info"))
    # E. recommendation
    if done and not q_bad:
        level, key = ("ok", "rm_rec_ready") if _sig_n(c1) == 0 else ("attention", "rm_rec_partial")
    elif not done and not problems:
        level, key = "ok", "rm_rec_none"
    else:
        level, key = "attention", "rm_rec_failed"
    rec_text = tr(key)
    advice = advice_of(c1, res["before"], ref, tr, s1)          # 0.28: what still differs + what YOU can do
    if advice and key in ("rm_rec_failed", "rm_rec_partial"):
        rec_text = " ".join(advice)
        if s1 in ("very_close", "close") and not [d for d in c1["diffs"] if d["group"] == "tone"
                                                  and d["sig"] in ("notable", "major")]:
            level = "ok"                            # tone already close: an explanation, not an alarm
    conf = p["conf"]
    clev = "high" if conf >= 0.75 else "medium" if conf >= 0.5 else "low"
    tech = [f"loudness-matched comparison; mastering chain: {res['master']}, character: {res['character'] or '-'}, "
            f"threshold {p['need']} dB, confidence {conf}",
            f"song: {b['lufs']:.1f} LUFS, TP {b['tp']:+.1f} dBTP, LRA {b['lra']:.1f} LU, PLR {b['crest']:.1f} dB, "
            f"corr {b['corr']:+.2f} | reference: {ref['lufs']:.1f} LUFS, TP {ref['tp']:+.1f}, LRA {ref['lra']:.1f}, "
            f"PLR {ref['crest']:.1f}, corr {ref['corr']:+.2f}",
            "tone zones before " + ", ".join(f"{k} {v:+.1f}" for k, v in c0["zones"].items()),
            "tone zones after  " + ", ".join(f"{k} {v:+.1f}" for k, v in c1["zones"].items()),
            f"recipe: {res['recipe'] or '-'}"] + \
           [f"round {lg['iter']}: mean diff {lg['distance']} dB, notable {lg['sig']}, changes {lg['changes'] or '-'}"
            for lg in res["log"]] + [tr("rm_sim_how"), tr("rm4_limits")] + \
           ([tr("rm_cached")] if res.get("cached") else [])
    r.update(diagnostics=dg, actions=acts, result=res_rows, status="done" if done else "nothing",
             verdict=tr("rm_v_" + s1), confidence=(clev, tr("rm_conf", c=int(conf * 100))), tech=tech,
             recommendation=dict(level=level, text=rec_text), listen=listen if done else None)
    return finish(r, tr, scored=False)


def advice_of(c, song, ref, tr, sim):
    """Concrete next steps for what Smart Reference Matching could not (or must not) change automatically."""
    sig = lambda d: d["sig"] in ("notable", "major")
    tone = [d for d in c["diffs"] if d["group"] == "tone" and sig(d)]
    dyn = {d["key"]: d for d in c["diffs"] if d["group"] == "dynamics" and sig(d)}
    st = [d for d in c["diffs"] if d["group"] == "stereo" and sig(d)]
    out = []
    if not tone and sim in ("very_close", "close"):
        out.append(tr("rm_adv_tone_ok"))
    elif tone:
        out.append(tr("rm_adv_tone", zones=", ".join(tr("rm_z_" + d["key"]) for d in tone)))
    if dyn:
        more = (dyn.get("lra") or dyn.get("density") or dyn.get("crest"))
        more = more["value"] > 0 if more else song["lra"] > ref["lra"]
        out.append(tr("rm_adv_dyn_more" if more else "rm_adv_dyn_less", a=f"{song['lra']:.1f}".replace(".", ","), r=f"{ref['lra']:.1f}".replace(".", ",")))
    if st:
        out.append(tr("rm_adv_stereo"))
    return out


def RM_F0(zone):
    from .album_smart import ZONES
    return next(f[1] for k, _l, _h, f in ZONES if k == zone)


def _sig_n(c):
    return sum(1 for d in c["diffs"] if d["group"] == "tone" and d["sig"] in ("notable", "major"))


def _dist(c):
    return float(np.mean([abs(v) for v in c["zones"].values()]))
