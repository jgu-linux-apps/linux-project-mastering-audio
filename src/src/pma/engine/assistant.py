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


def next_step(recs):
    """The first recommendation with something to do (error/warn/todo that has an action), else None."""
    return next((r for r in recs if r["sev"] in ("error", "warn", "todo") and r["action"]), None)


def badge(recs):
    return sum(1 for r in recs if r["sev"] in ("error", "warn", "todo"))
