"""SMART REPORT window – one look for every Smart feature (engine/report.py builds the data).
Sections: score, what was found, what SMART did, result before/after, recommendation (+ Accept / Reject),
technical details (collapsed). Several reports (e.g. many vocals) -> a picker at the top."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk  # noqa: E402

from ..i18n import tr  # noqa: E402

CSS = b"""
.sr-pill { border-radius: 999px; padding: 1px 10px; font-size: 0.85em; font-weight: 600; }
.sr-good { background: alpha(@success_color, 0.18); color: @success_color; }
.sr-light { background: alpha(@warning_color, 0.16); color: @warning_color; }
.sr-fix { background: alpha(@warning_color, 0.28); color: @warning_color; }
.sr-bad { background: alpha(@error_color, 0.22); color: @error_color; }
.sr-muted { background: alpha(@window_fg_color, 0.08); color: alpha(@window_fg_color, 0.7); }
.sr-score { font-size: 1.9em; font-weight: 800; }
.sr-section { font-weight: 700; font-size: 1.05em; }
.sr-card { padding: 14px; }
"""
_css_done = False

STATE = {"good": ("sr-good", "object-select-symbolic", "rp_s_good"), "none": ("sr-good", "object-select-symbolic", "rp_s_none"),
         "light": ("sr-light", "dialog-information-symbolic", "rp_s_light"),
         "fix": ("sr-fix", "dialog-warning-symbolic", "rp_s_fix"), "bad": ("sr-bad", "dialog-error-symbolic", "rp_s_bad"),
         "na": ("sr-muted", "content-loading-symbolic", "rp_s_na")}
ACT = {"fixed": ("object-select-symbolic", "success", "rp_k_fixed"), "kept": ("list-remove-symbolic", "dim-label", "rp_k_kept"),
       "failed": ("dialog-warning-symbolic", "warning", "rp_k_failed"), "info": ("dialog-information-symbolic", "dim-label", ""),
       "plan": ("go-next-symbolic", "accent", "rp_k_plan")}
STATUS = {"analysis": ("sr-light", "rp_st_analysis"), "applied": ("sr-good", "rp_st_applied"),
          "done": ("sr-good", "rp_st_done"), "nothing": ("sr-good", "rp_st_nothing"), "unchanged": ("sr-muted", "rp_st_unchanged"),
          "partial": ("sr-light", "rp_st_partial"), "error": ("sr-bad", "rp_st_error")}
from ..engine.report import ASSESS  # noqa: E402  one table for engine + window
REC = {"ok": ("sr-good", "rp_l_ok"), "attention": ("sr-fix", "rp_l_attention"), "problem": ("sr-bad", "rp_l_problem")}


def _css():
    global _css_done
    if _css_done:
        return
    p = Gtk.CssProvider()
    p.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    _css_done = True


def pill(text, cls):
    lb = Gtk.Label(label=text, valign=Gtk.Align.CENTER, wrap=True, max_width_chars=24,
                   justify=Gtk.Justification.CENTER)          # a long status wraps instead of widening the window
    lb.add_css_class("sr-pill")
    lb.add_css_class(cls)
    return lb


class SmartReport(Adw.Window):
    """reports: list of report dicts. on_accept(i) / on_reject(i): None hides the button; labels optional."""

    def __init__(self, parent, reports, on_accept=None, on_reject=None, accept_label=None, reject_label=None,
                 start=0, title=None):
        _css()
        super().__init__(transient_for=parent, modal=True, title=title or reports[0]["title"],
                         default_width=640, default_height=760)
        self.reports, self.on_accept, self.on_reject = reports, on_accept, on_reject
        self.include = [True] * len(reports)          # „uwzględnij” – per raport (np. per wokal przy Zastosuj)
        self.accept_label, self.reject_label = accept_label, reject_label
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar(show_title=False))
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for m in ("top", "bottom", "start", "end"):
            getattr(outer, f"set_margin_{m}")(18)
        if len(reports) > 1:
            g = Adw.PreferencesGroup()
            self.pick = Adw.ComboRow(title=tr("rp_pick"), model=Gtk.StringList.new([r["subject"] or r["title"]
                                                                                   for r in reports]))
            self.pick.set_selected(start)
            self.pick.connect("notify::selected", lambda *_: self._show())
            g.add(self.pick)
            outer.append(g)
        else:
            self.pick = None
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.append(self.body)
        tv.set_content(Gtk.ScrolledWindow(child=outer, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.set_content(tv)
        self._show()

    def _i(self):
        return self.pick.get_selected() if self.pick else 0

    def _show(self):
        while (c := self.body.get_first_child()) is not None:
            self.body.remove(c)
        r = self.reports[self._i()]
        b = self.body
        # header
        hd = Gtk.Box(spacing=10)
        hd.append(Gtk.Image(icon_name="audio-x-generic-symbolic"))
        t = Gtk.Label(label=r["title"], xalign=0, hexpand=True, wrap=True)
        t.add_css_class("title-3")
        hd.append(t)
        cls, key = STATUS.get(r.get("status", "done"), STATUS["done"])
        hd.append(pill(tr(key), cls))
        b.append(hd)
        ctx = Gtk.Label(label=r["context"] + (f" · {r['subject']}" if r.get("subject") else ""), xalign=0, wrap=True)
        ctx.add_css_class("dim-label")
        ctx.add_css_class("caption")
        b.append(ctx)
        if r.get("intro"):                                   # e.g. the Reference Track: name, length, format…
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.add_css_class("card")
            card.add_css_class("sr-card")
            hl = Gtk.Label(label=r.get("intro_title", ""), xalign=0)
            hl.add_css_class("heading")
            card.append(hl)
            g = Gtk.Grid(column_spacing=18, row_spacing=2)
            for n_, (k, v) in enumerate(r["intro"]):
                a_ = Gtk.Label(label=k, xalign=0)
                a_.add_css_class("dim-label")
                a_.add_css_class("caption")
                g.attach(a_, 0, n_, 1, 1)
                v_ = Gtk.Label(label=v, xalign=0, wrap=True, hexpand=True)
                v_.add_css_class("caption")
                g.attach(v_, 1, n_, 1, 1)
            card.append(g)
            b.append(card)
        if r.get("history"):
            h = Gtk.Label(label=r["history"], xalign=0, wrap=True)
            h.add_css_class("caption")
            h.add_css_class("warning")
            b.append(h)
        # 1. assessment (0.29 stage 7: one plain status, no 0–100 score)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("card")
        card.add_css_class("sr-card")
        top = Gtk.Box(spacing=8)
        lab = Gtk.Label(label=tr("rp_h_assess"), xalign=0, hexpand=True)
        lab.add_css_class("heading")
        top.append(lab)
        lvl, akey = ASSESS.get(r.get("assessment"), ASSESS["listen"])
        top.append(pill(tr(akey), REC[lvl][0]))
        card.append(top)
        if r.get("verdict"):
            v = Gtk.Label(label=r["verdict"], xalign=0, wrap=True)
            v.add_css_class("dim-label")
            card.append(v)
        conf = r.get("confidence")
        if conf and conf[0] != "high":
            c = Gtk.Label(label=tr("rp_conf_" + conf[0]) + (f" – {conf[1]}" if conf[1] else ""), xalign=0, wrap=True)
            c.add_css_class("caption")
            card.append(c)
        b.append(card)
        # 1. found
        if r.get("diagnostics"):
            b.append(self._head(r.get("heads", {}).get("found", "rp_h_found")))
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            for d in r["diagnostics"]:
                cls, icon, key = STATE[d["state"]]
                row = Gtk.Box(spacing=10)
                im = Gtk.Image(icon_name=icon)
                im.add_css_class("success" if cls == "sr-good" else "error" if cls == "sr-bad" else
                                 "dim-label" if cls == "sr-muted" else "warning")
                row.append(im)
                lb = Gtk.Label(label=d["label"] + (f"  ({d['note']})" if d.get("note") else ""), xalign=0, hexpand=True,
                               wrap=True)
                row.append(lb)
                row.append(pill(tr(key), cls))
                box.append(row)
            b.append(box)
            b.append(Gtk.Separator())
        # 3–5. plan / done / skipped
        acts = r.get("actions") or []
        if r.get("heads", {}).get("done"):
            groups = [(r["heads"]["done"], acts)]
        else:
            groups = [("rp_h_plan", [x for x in acts if x["kind"] == "plan"]),
                      ("rp_h_done", [x for x in acts if x["kind"] in ("fixed", "info")]),
                      ("rp_h_skipped", [x for x in acts if x["kind"] in ("kept", "failed")])]
        for head, items in groups:
            if items:
                self._actions(b, head, items)
        # 6. verification
        ver = r.get("verification")
        if ver:
            b.append(self._head("rp_h_verify"))
            vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)   # stacked: fits a 420 px window
            vl = ver["outcome"]
            vb.append(pill(tr("rp_vo_" + vl), {"improved": "sr-good", "no_change": "sr-good", "worse": "sr-bad",
                                                "unsafe": "sr-bad"}.get(vl, "sr-light")))
            vb.get_first_child().set_halign(Gtk.Align.START)
            vb.append(Gtk.Label(label=ver.get("text", ""), xalign=0, wrap=True, max_width_chars=40))
            b.append(vb)
            for line in ver.get("rounds") or []:
                ll = Gtk.Label(label="• " + line, xalign=0, wrap=True, max_width_chars=40)
                ll.add_css_class("caption")
                b.append(ll)
            b.append(Gtk.Separator())
        # 7. before / after
        if r.get("result"):
            b.append(self._head("rp_h_result"))
            grid = Gtk.Grid(column_spacing=24, row_spacing=4)
            heads = r.get("result_heads") or (tr("rp_before"), tr("rp_after"))
            for n, (h, k) in enumerate(((heads[0], "before"), (heads[1], "after"))):
                lb = Gtk.Label(label=h, xalign=0)
                lb.add_css_class("dim-label")
                lb.add_css_class("caption")
                grid.attach(lb, n + 1, 0, 1, 1)
            for i, x in enumerate(r["result"], 1):
                grid.attach(Gtk.Label(label=x["label"], xalign=0, hexpand=True), 0, i, 1, 1)
                for n, k in enumerate(("before", "after")):
                    v = Gtk.Label(label=x[k] or "–", xalign=0)
                    v.add_css_class("heading")
                    grid.attach(v, n + 1, i, 1, 1)
            b.append(grid)
            b.append(Gtk.Separator())
        # 8. charts – only real measurements; missing data is said, never drawn
        panel = None
        if r.get("charts") and r["charts"].get("before"):
            from .charts import ChartsPanel
            panel = ChartsPanel(r["charts"])
        if r.get("listen") or panel is not None or r.get("charts_none"):
            b.append(self._head("rp_h_charts"))
        if r.get("listen"):
            b.append(self._listen(r["listen"], panel))
        if panel is not None:
            b.append(panel)
        elif r.get("charts_none"):
            nl = Gtk.Label(label=r["charts_none"], xalign=0, wrap=True)
            nl.add_css_class("dim-label")
            b.append(nl)
        # 9. recommendation
        rec = r.get("recommendation")
        if rec:
            rh = Gtk.Box()
            l2 = Gtk.Label(label=tr("rp_h_rec"), xalign=0, hexpand=True)
            l2.add_css_class("sr-section")
            rh.append(l2)
            cls, key = REC[rec["level"]]
            rh.append(pill(tr(key), cls))
            b.append(rh)
            b.append(Gtk.Label(label=rec["text"], xalign=0, wrap=True))
        if r.get("includable"):
            sw = Adw.SwitchRow(title=tr("rp_include"), active=self.include[self._i()])
            idx = self._i()
            sw.connect("notify::active", lambda w, _p: self.include.__setitem__(idx, w.get_active()))
            g = Adw.PreferencesGroup()
            g.add(sw)
            b.append(g)
        cl = r.get("cleanup")
        if cl and (cl.get("on_accept") or cl.get("on_reject")):
            b.append(Gtk.Separator())
            b.append(self._head("rp_h_cleanup"))
            for key, items in (("rp_cl_accept", cl.get("on_accept") or []), ("rp_cl_reject", cl.get("on_reject") or [])):
                if not items:
                    continue
                from ..engine.report import mb
                tot = sum(x["size"] for x in items)
                hl = Gtk.Label(label=tr(key, n=len(items), size=mb(tot)), xalign=0, wrap=True)
                hl.add_css_class("heading")
                b.append(hl)
                for x in items[:12]:
                    row = Gtk.Box(spacing=10)
                    im = Gtk.Image(icon_name="user-trash-symbolic" if x["how"] == "trash" else "edit-clear-symbolic")
                    im.add_css_class("dim-label")
                    row.append(im)
                    row.append(Gtk.Label(label=x["label"], xalign=0, hexpand=True, wrap=True))
                    sz = Gtk.Label(label=mb(x["size"]) + " · " + tr("rp_cl_" + x["how"]))
                    sz.add_css_class("caption")
                    sz.add_css_class("dim-label")
                    row.append(sz)
                    b.append(row)
                if len(items) > 12:
                    more = Gtk.Label(label=tr("rp_cl_more", n=len(items) - 12), xalign=0)
                    more.add_css_class("dim-label")
                    b.append(more)
            safe = Gtk.Label(label=tr("rp_cl_safe"), xalign=0, wrap=True)
            safe.add_css_class("caption")
            safe.add_css_class("dim-label")
            b.append(safe)
        btns = Gtk.Box(spacing=10, homogeneous=True)
        i = self._i()
        if self.on_accept:
            ok = Gtk.Button(label=self.accept_label or tr("rp_accept"))
            ok.add_css_class("suggested-action")
            ok.add_css_class("pill")
            ok.connect("clicked", lambda *_: self._act(self.on_accept, i))
            btns.append(ok)
        if self.on_reject:
            no = Gtk.Button(label=self.reject_label or tr("rp_reject"))
            no.add_css_class("pill")
            no.connect("clicked", lambda *_: self._act(self.on_reject, i))
            btns.append(no)
        if btns.get_first_child():
            b.append(btns)
        # technical details
        if r.get("tech"):
            ex = Gtk.Expander(label=tr("rp_tech"))
            tv = Gtk.Label(label="\n".join(str(x) for x in r["tech"]), xalign=0, wrap=True, selectable=True)
            tv.add_css_class("monospace")
            tv.add_css_class("caption")
            ex.set_child(tv)
            b.append(ex)

    def _listen(self, ls, panel=None):
        """Before / After, loudness matched for listening only (the exported material is not changed)."""
        from .abplayer import ABPlayer
        if getattr(self, "_ab", None) is None:
            self._ab = ABPlayer()
            self.connect("close-request", lambda *_: (self._ab.stop(), False)[1])
        ab = self._ab
        la, lb_ = ls.get("a_lufs"), ls.get("b_lufs")
        if la is None or lb_ is None:                        # loudness unknown -> play both as they are
            la = lb_ = -14.0
        ga, gb, _ref = ABPlayer.matched_gains(la, lb_)
        if ab.paths != (ls["a"], ls["b"]):
            ab.stop()
            ab.paths, ab._gain_db, ab.side = (ls["a"], ls["b"]), (ga, gb), "b"
        box = Gtk.Box(spacing=8)
        box.add_css_class("card")
        box.add_css_class("sr-card")
        play = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text=tr("play"))
        play.add_css_class("circular")
        play.connect("clicked", lambda *_: ab.toggle())
        box.append(play)
        a = Gtk.ToggleButton(label=ls.get("a_label", tr("rp_before")), active=ab.side == "a")
        bb = Gtk.ToggleButton(label=ls.get("b_label", tr("rp_after")), active=ab.side != "a", group=a)
        a.connect("toggled", lambda w: w.get_active() and ab.set_side("a"))
        bb.connect("toggled", lambda w: w.get_active() and ab.set_side("b"))
        box.append(a)
        box.append(bb)
        lb = Gtk.Label(label=tr("rp_listen_matched", d=abs(ga - gb)), xalign=0, wrap=True, hexpand=True)
        lb.add_css_class("caption")
        lb.add_css_class("dim-label")
        box.append(lb)
        if panel is not None:                     # 0.28: „Wykres” – the charts follow this player (side + position)
            panel.bind_player(ab)
            wb = Gtk.ToggleButton(tooltip_text=tr("ch_ab_tip"))
            wc = Gtk.Box(spacing=6)
            wc.append(Gtk.Image(icon_name="utilities-system-monitor-symbolic"))
            wc.append(Gtk.Label(label=tr("ch_ab_btn")))
            wb.set_child(wc)
            wb.set_active(panel.btn.get_active())
            wb.connect("toggled", lambda w: panel.reveal(w.get_active()))
            panel.btn.connect("toggled", lambda w: wb.get_active() != w.get_active() and wb.set_active(w.get_active()))
            box.append(wb)
            self._ab_btn = wb
        return box

    def _actions(self, b, head, items):
        b.append(self._head(head))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for a in items:
            icon, cls, key = ACT[a["kind"]]
            row = Gtk.Box(spacing=10)
            im = Gtk.Image(icon_name=icon, valign=Gtk.Align.START)
            im.add_css_class(cls)
            row.append(im)
            txt = a["text"][:1].upper() + a["text"][1:]
            row.append(Gtk.Label(label=txt, xalign=0, wrap=True, hexpand=True))
            if key and a["kind"] != "plan":
                k = Gtk.Label(label=tr(key), valign=Gtk.Align.START)
                k.add_css_class("caption")
                k.add_css_class("dim-label")
                row.append(k)
            box.append(row)
        b.append(box)
        b.append(Gtk.Separator())

    def _head(self, key):
        lb = Gtk.Label(label=tr(key), xalign=0)
        lb.add_css_class("sr-section")
        return lb

    def _act(self, cb, i):
        keep = cb(i)
        if not keep:
            self.close()


def remove_items(items, protected=()):
    """Sprzątanie po decyzji użytkownika. 'trash' -> kosz systemu (da się przywrócić), 'cache' -> usunięcie, ale
    tylko wewnątrz cache aplikacji. Nigdy: pliki z `protected` (oryginały, pliki używane w projekcie).
    -> (usunięte, bajty, pominięte)."""
    import os
    import shutil
    from gi.repository import Gio
    from ..engine.common import CACHE_ROOT
    prot = {os.path.realpath(p) for p in protected if p}
    root = os.path.realpath(CACHE_ROOT) + os.sep
    n = size = skipped = 0
    for x in items:
        p = os.path.realpath(x["path"])
        if p in prot or not os.path.exists(p) or any(q.startswith(p + os.sep) for q in prot):
            skipped += 1
            continue
        try:
            if x["how"] == "cache":
                if not p.startswith(root):
                    skipped += 1
                    continue
                shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
            else:
                Gio.File.new_for_path(p).trash(None)
            n += 1
            size += x["size"]
        except Exception:  # noqa: BLE001 – kosz niedostępny itp.: plik zostaje, nic nie kasujemy na stałe
            skipped += 1
    return n, size, skipped
