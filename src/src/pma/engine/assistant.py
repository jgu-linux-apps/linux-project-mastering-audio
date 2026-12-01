"""Smart Project Assistant (0.26): reads the state of the whole project and says what is done, what needs
attention and what the next sensible step is. No audio processing of its own – every action runs an existing
feature (Smart Cleanup & Repair, Mastering Doctor, Smart Album, Smart Export, Smart Batch).

Done operations are remembered per file with a fingerprint (size + modification time), so an operation is not
offered again while the material has not changed – and it is offered again (as "changed") when it has.
Input is a plain dict snapshot built by the UI (no GTK objects) -> list of recommendations, most important first."""
import os

ORDER = {"error": 0, "warn": 1, "todo": 2, "info": 3, "ok": 4}


def fingerprint(path):
    try:
        st = os.stat(path)
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def _rec(key, sev, area, action=None, **args):
    return dict(key=key, sev=sev, area=area, action=action, args=args)


def status(done, kind, path):
    """'never' | 'done' | 'changed' for one operation on one file."""
    d = (done.get(kind) or {}).get(path)
    if not d:
        return "never"
    return "done" if d.get("fp") == fingerprint(path) else "changed"


def assess(s):
    """s = dict(vocals=[dict(name, path, rendering, error, smart, cleaned)], vocal_busy,
                album=[dict(name, path, analyzing, error, fixed)], album_busy, master, export_key,
                export_ready, last_post_warn, batch=dict(n, ok, err) | None, done={kind: {path: {...}}})"""
    out = []
    done = s.get("done") or {}
    voc, alb = s.get("vocals") or [], s.get("album") or []
    if not voc and not alb:
        return [_rec("as_empty", "todo", "project")]
    # ------------------------------------------------------------ Vocals
    if voc:
        missing = [v["name"] for v in voc if not os.path.exists(v["path"])]
        if missing:
            out.append(_rec("as_v_missing", "error", "vocal", names=", ".join(missing[:4]), n=len(missing)))
        errs = [v["name"] for v in voc if v.get("error")]
        if errs:
            out.append(_rec("as_v_error", "error", "vocal", names=", ".join(errs[:4]), n=len(errs)))
        busy = sum(1 for v in voc if v.get("rendering"))
        if busy:
            out.append(_rec("as_v_rendering", "info", "vocal", n=busy))
        never = [v for v in voc if status(done, "clean", v["path"]) == "never" and not v.get("cleaned")]
        changed = [v for v in voc if status(done, "clean", v["path"]) == "changed"]
        if changed:
            out.append(_rec("as_v_changed", "todo", "vocal", "clean_changed", n=len(changed),
                            names=", ".join(v["name"] for v in changed[:4])))
        if never:
            out.append(_rec("as_v_clean", "todo", "vocal", "clean_new", n=len(never)))
        warn = sum((done.get("clean") or {}).get(v["path"], {}).get("warn", 0) for v in voc
                   if status(done, "clean", v["path"]) == "done")
        if warn:
            out.append(_rec("as_v_listen", "warn", "vocal", "clean_report", n=warn))
        if not any(status(done, "doctor:vocal", v["path"]) != "never" for v in voc) and not busy:
            out.append(_rec("as_v_doctor", "info", "vocal", "doctor_vocal"))
        _vocal_context(s, voc, out)
        smart = sum(1 for v in voc if v.get("smart") and not v.get("error") and not v.get("rendering"))
        if voc and not busy and not errs and not never and not changed:
            out.append(_rec("as_v_ready", "ok", "vocal", n=len(voc), smart=smart))
    # ------------------------------------------------------------ Album
    if alb:
        missing = [a["name"] for a in alb if not os.path.exists(a["path"])]
        if missing:
            out.append(_rec("as_a_missing", "error", "album", names=", ".join(missing[:4]), n=len(missing)))
        errs = [a["name"] for a in alb if a.get("error")]
        if errs:
            out.append(_rec("as_a_error", "error", "album", names=", ".join(errs[:4]), n=len(errs)))
        busy = sum(1 for a in alb if a.get("analyzing")) or s.get("album_busy")
        if busy:
            out.append(_rec("as_a_busy", "info", "album"))
        ok = [a for a in alb if not a.get("error") and not a.get("analyzing")]
        dr_never = [a for a in ok if status(done, "doctor:album", a["path"]) == "never" and not a.get("fixed")]
        dr_changed = [a for a in ok if status(done, "doctor:album", a["path"]) == "changed"]
        if dr_changed:
            out.append(_rec("as_a_dr_changed", "todo", "album", "doctor_album", n=len(dr_changed)))
        elif dr_never:
            out.append(_rec("as_a_doctor", "todo", "album", "doctor_album", n=len(dr_never)))
        if ok and s.get("master") != "smart" and len(ok) >= 2:
            out.append(_rec("as_a_smart", "info", "album", "album_smart"))
        _album_context(s, ok, busy, out)
        exp = done.get("export") or {}
        if ok and not busy:
            if not exp:
                out.append(_rec("as_a_export", "todo", "album", "export", n=len(ok)))
            elif exp.get("key") != s.get("export_key"):
                out.append(_rec("as_a_export_changed", "todo", "album", "export", n=len(ok)))
            elif exp.get("warn"):
                out.append(_rec("as_a_qc_warn", "warn", "album", "export_report", n=exp["warn"]))
            else:
                out.append(_rec("as_a_done", "ok", "album", "open_export", n=exp.get("files", 0)))
    # ------------------------------------------------------------ Smart Batch (last run)
    b = s.get("batch")
    if b and b.get("err"):
        out.append(_rec("as_b_err", "warn", "vocal", None, err=b["err"], n=b["n"]))
    out.sort(key=lambda r: ORDER[r["sev"]])
    return out


# ---------------------------------------------------------------- 0.29 stage 8: Smart Assistant ★ context
# Every line says WHY (args carry the measured values); nothing is invented: a value that was not measured is not
# mentioned. Actions only open / run an existing feature in the mode the user chose – MANUAL gets information only.
ROLE_KEYS = ("lead", "lead2", "double", "chorus", "adlib", "backing", "unknown")


def _vocal_context(s, voc, out):
    raw = [v["name"] for v in voc if v.get("preset") == "raw"]
    if raw:
        out.append(_rec("as_v_raw", "info", "vocal", None, n=len(raw), names=", ".join(raw[:4])))
    off = [v["name"] for v in voc if v.get("smart_off")]
    if off:
        out.append(_rec("as_v_smart_off", "info", "vocal", None, n=len(off), names=", ".join(off[:4])))
    bal = s.get("roles")
    mode = s.get("vocal_mode") or "manual"
    if bal and bal.get("tracks"):
        by = {}
        for t in bal["tracks"]:
            by.setdefault(t["role"] if t.get("certain") else "unknown", []).append(t["name"])
        parts = {k: ", ".join(by[k][:3]) + (f" +{len(by[k]) - 3}" if len(by[k]) > 3 else "") for k in ROLE_KEYS if k in by}
        out.append(_rec("as_v_roles", "info", "vocal", None, roles_list=list(parts.items())))
        if bal.get("lead_confidence") not in (None, "certain"):    # a guess is never shown as a recognition
            names = [t["name"] for t in bal["tracks"] if t.get("id") in set(bal.get("needs_confirm") or [])
                     | set(bal.get("ambiguous") or []) | set(bal.get("leads") or [])] or [t["name"] for t in bal["tracks"]]
            out.append(_rec("as_v_lead_unsure", "todo", "vocal", None, names=", ".join(names[:4])))
        loud = [t for t in bal["tracks"] if t.get("certain") and t["role"] in ("adlib", "backing") and t.get("cut", 0) > 0
                and t.get("reason") == "bal_cut"]
        if loud and not s.get("vocal_auto_done"):
            worst = max(loud, key=lambda t: t["cut"])
            out.append(_rec("as_v_balance", "todo" if mode != "manual" else "info", "vocal",
                            "vocal_auto" if mode != "manual" else None, n=len(loud), name=worst["name"],
                            rel=worst.get("rel", 0.0), cut=worst["cut"], mode=mode))
        elif not loud and len(bal["tracks"]) > 1 and bal.get("lead_level") is not None:
            out.append(_rec("as_v_balance_ok", "ok", "vocal", None))
    elif s.get("roles_error"):
        out.append(_rec("as_v_roles_none", "info", "vocal", None))
    if mode != "manual" and not s.get("vocal_auto_done") and not any(v.get("rendering") for v in voc):
        out.append(_rec("as_v_auto", "info", "vocal", "vocal_auto", mode=mode))


def _album_context(s, ok, busy, out):
    st = s.get("album_stats") or {}
    if busy or len(ok) < 1:
        return
    lufs, lra = st.get("lufs") or [], st.get("lra") or []
    if len(lufs) >= 2:
        d = max(lufs) - min(lufs)
        out.append(_rec("as_a_loud_spread", "info", "album", None, d=d, lo=min(lufs), hi=max(lufs)))
    if len(lra) >= 2 and max(lra) - min(lra) > 6.0:
        out.append(_rec("as_a_dyn_spread", "info", "album", None, lo=min(lra), hi=max(lra)))
    sp = st.get("tone_spread")
    if sp is not None:
        if sp >= 2.5 and s.get("master") != "smart":
            out.append(_rec("as_a_tone_varied", "todo", "album", "album_smart", sp=sp))
        else:
            out.append(_rec("as_a_tone_ok" if sp < 2.5 else "as_a_tone_smart", "ok", "album", None, sp=sp))
    if st.get("ref") and not st.get("ref_matched"):
        out.append(_rec("as_a_ref", "info", "album", "album_ref", name=st.get("ref_name", "")))
    if st.get("meta") is False:
        out.append(_rec("as_a_meta", "info", "album", None))
    if st.get("pre_warn"):
        out.append(_rec("as_a_pre_warn", "warn", "album", "export", n=st["pre_warn"]))
    mode = s.get("album_mode") or "manual"
    if mode != "manual" and not s.get("album_auto_done"):
        out.append(_rec("as_a_auto", "info", "album", "album_auto", mode=mode))


def text(r, tr):
    """One recommendation -> the user's sentence (modes and roles translated, never internal ids)."""
    a = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in r["args"].items()}
    if "mode" in a:
        a["mode"] = tr("auto_mode_" + a["mode"])
    if "roles_list" in a:
        a["roles"] = "; ".join(f"{tr('bal_role_' + k)}: {v}" for k, v in a.pop("roles_list"))
    return tr(r["key"], **a)


def next_step(recs):
    """The first recommendation with something to do (error/warn/todo that has an action), else None."""
    return next((r for r in recs if r["sev"] in ("error", "warn", "todo") and r["action"]), None)


def badge(recs):
    return sum(1 for r in recs if r["sev"] in ("error", "warn", "todo"))
