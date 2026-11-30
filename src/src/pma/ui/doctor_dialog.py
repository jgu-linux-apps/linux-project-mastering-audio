"""Mastering Doctor window: one Analyze button, one report, one Apply fixes button,
Before / After listening (level-matched) and Accept / Undo. Shared by Vocals and Album (context)."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..engine import doctor as D  # noqa: E402
from ..i18n import tr  # noqa: E402
from .. import log as L  # noqa: E402
from . import common as C  # noqa: E402
from .abplayer import ABPlayer  # noqa: E402

ICONS = {"ok": "emblem-ok-symbolic", "info": "dialog-information-symbolic", "fix": "emblem-system-symbolic",
         "warn": "dialog-warning-symbolic"}
METRICS = (("lufs", "LUFS", "{:.1f}"), ("tp", "dBTP", "{:+.1f}"), ("lra", "LRA", "{:.1f}"), ("plr", "PLR", "{:.1f}"),
           ("bass", "bass", "{:+.1f}"), ("mud", "mud", "{:+.1f}"), ("harsh", "harsh", "{:+.1f}"),
           ("air", "air", "{:+.1f}"), ("corr", "L/R", "{:+.2f}"))


class DoctorDialog(Adw.Window):
    """items: list of dict(name, path, after=None, fixed=None). context: 'album' (fixes allowed) or 'vocal'.
    on_accept(item, fixed_path_or_None, recipe_or_None) – album only."""

    def __init__(self, win, executor, items, context="album", start=0, on_accept=None):
        super().__init__(transient_for=win, modal=True, title=tr("dr_title"), default_width=820,
                         default_height=700)
        self.win, self.ex, self.items, self.ctx, self.on_accept = win, executor, items, context, on_accept
        self.state = {}             # index -> dict(m, f, recipe, fixed, m2, f2)
        self.tok = 0
        self.ab = ABPlayer(on_state=self._sync)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        self.analyze_btn = Gtk.Button(label=tr("dr_analyze"))
        self.analyze_btn.add_css_class("suggested-action")
        self.analyze_btn.connect("clicked", lambda *_: self.analyze())
        hb.pack_start(self.analyze_btn)
        self.spin = Gtk.Spinner(visible=False)
        hb.pack_start(self.spin)
        tv.add_top_bar(hb)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(18)
        intro = Gtk.Label(label=tr("dr_intro_" + context), wrap=True, xalign=0)
        intro.add_css_class("dim-label")
        box.append(intro)
        g = Adw.PreferencesGroup()
        self.pick = Adw.ComboRow(title=tr("dr_item"), model=Gtk.StringList.new([it["name"] for it in items]))
        self.pick.set_selected(min(start, len(items) - 1))
        self.pick.connect("notify::selected", lambda *_: self._show())
        self.pick.set_visible(len(items) > 1)
        g.add(self.pick)
        box.append(g)
        self.verdict = Gtk.Label(wrap=True, xalign=0)
        self.verdict.add_css_class("title-4")
        box.append(self.verdict)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.add_css_class("boxed-list")
        box.append(self.list)
        self.grid = Gtk.Grid(column_spacing=16, row_spacing=2, halign=Gtk.Align.START, visible=False)
        box.append(self.grid)
        tv.set_content(Gtk.ScrolledWindow(child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        bar = Gtk.Box(spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(bar, f"set_margin_{m}")(10)
        self.play = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text=tr("dr_play"), sensitive=False)
        self.play.connect("clicked", lambda *_: self.ab.toggle())
        self.side_a = Gtk.ToggleButton(label=tr("dr_before"), sensitive=False)
        self.side_b = Gtk.ToggleButton(label=tr("dr_after"), group=self.side_a, active=True, sensitive=False)
        self.side_a.connect("toggled", lambda b: b.get_active() and self.ab.set_side("a"))
        self.side_b.connect("toggled", lambda b: b.get_active() and self.ab.set_side("b"))
        sides = Gtk.Box()
        sides.add_css_class("linked")
        sides.append(self.side_a)
        sides.append(self.side_b)
        for w in (self.play, sides):
            bar.append(w)
        bar.append(Gtk.Box(hexpand=True))
        self.undo_btn = Gtk.Button(label=tr("dr_undo"), visible=False)
        self.undo_btn.connect("clicked", lambda *_: self._undo())
        self.apply_btn = Gtk.Button(label=tr("dr_apply"), sensitive=False, visible=context == "album")
        self.apply_btn.connect("clicked", lambda *_: self._apply())
        self.accept_btn = Gtk.Button(label=tr("dr_accept"), visible=False)
        self.accept_btn.add_css_class("suggested-action")
        self.accept_btn.connect("clicked", lambda *_: self._accept())
        self.report_btn = Gtk.Button(label=tr("rp_open_report"), sensitive=False,
                                     tooltip_text=tr("rp_open_report_tip"))
        self.report_btn.connect("clicked", lambda *_: self._report())
        for w in (self.report_btn, self.undo_btn, self.apply_btn, self.accept_btn):
            bar.append(w)
        tv.add_bottom_bar(bar)
        self.set_content(tv)
        self.connect("close-request", self._closing)
        self._show()

    # ------------------------------------------------------------ helpers
    def _i(self):
        i = self.pick.get_selected()
        return 0 if i == Gtk.INVALID_LIST_POSITION else i

    def _busy(self, on):
        self.spin.set_visible(on)
        self.spin.set_spinning(on)
        self.analyze_btn.set_sensitive(not on)
        if on:
            self.apply_btn.set_sensitive(False)

    def _closing(self, *_):
        self.ab.stop()
        self.tok += 1
        return False

    def _sync(self):
        self.play.set_icon_name("media-playback-pause-symbolic" if self.ab.playing else "media-playback-start-symbolic")

    # ------------------------------------------------------------ analysis
    def analyze(self):
        i, it = self._i(), self.items[self._i()]
        self.tok += 1
        tok = self.tok
        self._busy(True)
        self.verdict.set_text(tr("dr_busy"))
        fut = self.ex.submit(D.check_path, it["path"], self.ctx)
        fut.add_done_callback(lambda f: GLib.idle_add(self._analyzed, tok, i, f))

    def _analyzed(self, tok, i, fut):
        if tok != self.tok:
            return False
        self._busy(False)
        try:
            m, f, recipe = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"doctor: {e}", "error", tag="doctor")
            self.verdict.set_text(str(e))
            return False
        st = self.state.setdefault(i, {})
        st.update(m=m, f=f, recipe=recipe)
        note = getattr(self.win, "assistant_note", None)
        if note:
            note("doctor:" + self.ctx, self.items[i]["path"])
        it = self.items[i]
        if self.ctx == "vocal" and it.get("after"):          # Before = recording, After = Smart processing
            st["fixed"] = it["after"]
            st["after_lufs"] = self.ex.submit(D.lufs_of, it["after"]).result()
        self._show()
        return False

    def _apply(self):
        i = self._i()
        st = self.state.get(i)
        if not st or not st.get("recipe"):
            return
        keys = [d["key"] for d in st["f"] if d["sev"] == "fix"]
        self.tok += 1
        tok = self.tok
        self._busy(True)
        self.verdict.set_text(tr("dr_fixing"))
        fut = self.ex.submit(D.fix_path, self.items[i]["path"], st["recipe"], keys)
        fut.add_done_callback(lambda f: GLib.idle_add(self._fixed, tok, i, f))

    def _fixed(self, tok, i, fut):
        if tok != self.tok:
            return False
        self._busy(False)
        try:
            out, m2, f2 = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"doctor: {e}", "error", tag="doctor")
            self.verdict.set_text(str(e))
            return False
        from ..engine.intel.auto import verify as VF
        oc = VF.findings_outcome(self.state[i].get("f"), f2, True)[0]
        # 0.29 stage 7: a correction that made it worse is not offered – the original stays (safer version)
        self.state[i].update(fixed=out, m2=m2, f2=f2, pending=oc != "worse", worse=oc == "worse")
        self._show()
        if oc == "worse":
            self.verdict.set_text(tr("rp_dr_worse"))
        else:
            self.ab.play()
        return False

    def _accept(self):
        i = self._i()
        st = self.state.get(i, {})
        if self.on_accept and st.get("fixed"):
            self.on_accept(self.items[i], st["fixed"], st["recipe"])
            self.items[i]["fixed"] = st["fixed"]
            st["pending"] = False
            self.win.toast(tr("dr_accepted", name=self.items[i]["name"]))
        self._show()

    def _undo(self):
        i = self._i()
        if self.on_accept:
            self.on_accept(self.items[i], None, None)
        self.items[i]["fixed"] = None
        self.ab.stop()
        st = self.state.get(i, {})
        for k in ("fixed", "m2", "f2", "pending"):
            st.pop(k, None)
        self.win.toast(tr("dr_undone", name=self.items[i]["name"]))
        self._show()

    # ------------------------------------------------------------ report
    def _show(self):
        i = self._i()
        it, st = self.items[i], self.state.get(i, {})
        self.list.remove_all()
        self.grid.set_visible(False)
        f = st.get("f2") or st.get("f")
        if not f:
            self.verdict.set_text(tr("dr_press") if not it.get("fixed") else tr("dr_has_fix"))
            self.apply_btn.set_sensitive(False)
            self.undo_btn.set_visible(bool(it.get("fixed")) and self.ctx == "album")
            self.accept_btn.set_visible(False)
            self.report_btn.set_sensitive(False)
            self._ab_load(it, st)
            return
        n_fix = sum(1 for d in st["f"] if d["sev"] == "fix")
        n_warn = sum(1 for d in st["f"] if d["sev"] == "warn")
        if st.get("f2"):
            self.verdict.set_text(tr("dr_after_verdict"))
        elif n_fix or n_warn:
            self.verdict.set_text(tr("dr_verdict", fix=n_fix, warn=n_warn))
        else:
            self.verdict.set_text(tr("dr_verdict_ok"))
        for d in sorted(f, key=lambda d: -D.SEVERITY.index(d["sev"])):
            row = Adw.ActionRow(title=C.esc(tr("drk_" + d["key"])))
            sub = tr("dr_" + d["why"])
            if d["value"]:
                sub = f"{d['value']}  ({tr('dr_normal')} {d['normal']}) – " + sub
            if d.get("action"):
                sub += "\n→ " + tr("dr_" + d["action"])
            row.set_subtitle(C.esc(sub))
            row.set_subtitle_lines(4)
            img = Gtk.Image(icon_name=ICONS[d["sev"]])
            img.add_css_class({"ok": "success", "info": "dim-label", "fix": "accent", "warn": "warning"}[d["sev"]])
            row.add_prefix(img)
            lab = Gtk.Label(label=tr("dr_sev_" + d["sev"]))
            lab.add_css_class("caption")
            row.add_suffix(lab)
            self.list.append(row)
        if st.get("m2"):
            self._grid(st["m"], st["m2"])
        self.apply_btn.set_sensitive(bool(st.get("recipe")) and not st.get("f2"))
        self.accept_btn.set_visible(bool(st.get("pending")))
        self.report_btn.set_sensitive(bool(st.get("f")))
        self.undo_btn.set_visible(self.ctx == "album" and bool(st.get("f2") or it.get("fixed")))
        self._ab_load(it, st)

    def _report(self):
        from ..engine import report as RP
        from .smart_report import SmartReport
        i = self._i()
        it, st = self.items[i], self.state.get(i, {})
        m1, m2 = st.get("m") or {}, st.get("m2") or {}
        rows = [dict(label=name, before=fmt.format(m1[k]), after=fmt.format(m2[k]))
                for k, name, fmt in METRICS if k in m1 and k in m2]
        fixed = st.get("fixed") if not st.get("worse") else None
        rp = RP.doctor(it["name"], it["path"], st.get("f"), st.get("f2") if fixed else None, fixed, rows, tr,
                       pending=bool(st.get("pending")))
        if fixed and rp.get("listen"):
            rp["listen"].update(a_lufs=m1.get("lufs"), b_lufs=m2.get("lufs"))
        if st.get("worse"):
            rp["verification"] = RP.verification("worse", tr, lines=[tr("rp_dr_worse")])
            rp["assessment"] = "unsafe"
            rp["recommendation"] = dict(level="problem", text=tr("rp_dr_rec_worse"))
        self.ab.stop()
        SmartReport(self, [rp]).present()

    def _grid(self, m1, m2):
        g = self.grid
        while (c := g.get_first_child()):
            g.remove(c)
        for c, h in enumerate(("", tr("dr_before"), tr("dr_after")), 0):
            lab = Gtk.Label(label=h, xalign=1)
            lab.add_css_class("caption-heading")
            g.attach(lab, c, 0, 1, 1)
        for r, (k, name, fmt) in enumerate(METRICS, 1):
            if k not in m1 or k not in m2:
                continue
            lab = Gtk.Label(label=name, xalign=0)
            lab.add_css_class("dim-label")
            g.attach(lab, 0, r, 1, 1)
            for c, m in ((1, m1), (2, m2)):
                v = Gtk.Label(label=fmt.format(m[k]), xalign=1, width_chars=8)
                v.add_css_class("numeric")
                g.attach(v, c, r, 1, 1)
        g.set_visible(True)

    def _ab_load(self, it, st):
        b = st.get("fixed") or it.get("fixed")
        ok = bool(b) and os.path.exists(b)
        for w in (self.play, self.side_a, self.side_b):
            w.set_sensitive(ok)
        if not ok:
            self.ab.stop()
            return
        if self.ab.paths == (it["path"], b):
            return
        la = st.get("m", {}).get("lufs")
        lb = st.get("after_lufs", st.get("m2", {}).get("lufs", la))
        ga, gb = (ABPlayer.matched_gains(la, lb)[:2] if la is not None and lb is not None else (0.0, 0.0))
        try:
            self.win.album.ab.stop()
            self.ab.load(it["path"], b, ga, gb)
            self.ab.set_side("b" if self.side_b.get_active() else "a")
        except Exception as e:  # noqa: BLE001
            L.log(f"doctor A/B: {e}", "error", tag="doctor")
