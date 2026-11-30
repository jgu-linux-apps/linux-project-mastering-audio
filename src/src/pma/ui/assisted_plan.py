"""SMART ASSISTED – the plan window (0.29 stage 6), shared by VOCALS and ALBUM.

groups: [dict(title, subtitle, items=[dict(id, text, why, risk, safe, checked, value, vmin, vmax, unit, depends)])]
  id       – unique key; checked default = safe
  value    – optional editable number (e.g. a level change in dB); vmin/vmax/unit for the spin button
  depends  – ids that must stay checked; unchecking one unchecks and disables this item with a note
  info     – True: a line without a checkbox (e.g. "preset RAP kept", "nothing to do")
on_run(selected: {id: value or True}) – called with ONLY the checked items; on_reject() – plan rejected.
Nothing is applied by this window.
"""
from gi.repository import Adw, Gtk

from ..i18n import tr
from . import common as C


class AssistedPlan(Adw.Window):
    def __init__(self, parent, title, intro, groups, on_run, on_reject=None):
        super().__init__(transient_for=parent, modal=True, title=title, default_width=600, default_height=760)
        self.groups, self.on_run, self.on_reject = groups, on_run, on_reject
        self.rows = {}                     # id -> (check, spin, row, item)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(16)
        lb = Gtk.Label(label=intro, xalign=0, wrap=True)
        lb.add_css_class("dim-label")
        box.append(lb)
        for g in groups:
            pg = Adw.PreferencesGroup(title=C.esc(g["title"]), description=C.esc(g.get("subtitle") or ""))
            for it in g["items"]:
                row = Adw.ActionRow(title=C.esc(it["text"]), subtitle=C.esc(self._sub(it)))
                row.set_title_lines(0)
                row.set_subtitle_lines(0)
                chk = spin = None
                if not it.get("info"):
                    chk = Gtk.CheckButton(active=bool(it.get("checked", it.get("safe"))), valign=Gtk.Align.CENTER)
                    chk.connect("toggled", lambda *_: self._deps())
                    row.add_prefix(chk)
                    row.set_activatable_widget(chk)
                    if it.get("value") is not None:
                        spin = Gtk.SpinButton.new_with_range(it.get("vmin", 0.0), it.get("vmax", 12.0), 0.5)
                        spin.set_value(float(it["value"]))
                        spin.set_valign(Gtk.Align.CENTER)
                        spin.set_tooltip_text(tr("asp_value_tip"))
                        row.add_suffix(spin)
                        if it.get("unit"):
                            row.add_suffix(Gtk.Label(label=it["unit"], css_classes=["dim-label"]))
                else:
                    row.add_prefix(Gtk.Image(icon_name="dialog-information-symbolic"))
                pg.add(row)
                self.rows[it["id"]] = (chk, spin, row, it)
            box.append(pg)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        btns.set_homogeneous(False)
        safe = Gtk.Button(label=tr("asp_safe"), tooltip_text=tr("asp_safe_tip"))
        safe.connect("clicked", lambda *_: self.select_safe())
        rej = Gtk.Button(label=tr("asp_reject"))
        rej.connect("clicked", lambda *_: self._reject())
        run = Gtk.Button(label=tr("asp_run"))
        run.add_css_class("suggested-action")
        run.connect("clicked", lambda *_: self._run())
        self.run_btn = run
        for b in (safe, rej, run):
            btns.append(b)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=3, halign=Gtk.Align.END)
        flow.append(btns)
        box.append(flow)
        tv.set_content(Gtk.ScrolledWindow(child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.set_content(tv)
        self._deps()

    @staticmethod
    def _sub(it):
        parts = [it.get("why") or ""]
        if it.get("risk"):
            parts.append("⚠ " + it["risk"])
        return "\n".join(p for p in parts if p)

    def _deps(self):
        """Unchecked item -> items depending on it are unchecked, greyed out and say why (plan updated)."""
        changed = True
        while changed:
            changed = False
            for iid, (chk, _spin, row, it) in self.rows.items():
                if chk is None:
                    continue
                miss = [d for d in it.get("depends") or [] if d in self.rows and self.rows[d][0] is not None
                        and not self.rows[d][0].get_active()]
                row.set_sensitive(not miss)
                if miss and chk.get_active():
                    chk.set_active(False)
                    changed = True
                row.set_subtitle(C.esc(self._sub(it) + ("\n" + tr("asp_dep_off") if miss else "")))
        n = sum(1 for c, *_ in self.rows.values() if c is not None and c.get_active())
        self.run_btn.set_label(tr("asp_run_n", n=n) if n else tr("asp_run"))
        self.run_btn.set_sensitive(n > 0)

    def select_safe(self):
        for chk, _s, _r, it in self.rows.values():
            if chk is not None:
                chk.set_active(bool(it.get("safe")))
        self._deps()

    def selected(self):
        out = {}
        for iid, (chk, spin, row, it) in self.rows.items():
            if chk is not None and chk.get_active() and row.get_sensitive():
                out[iid] = round(spin.get_value(), 1) if spin is not None else True
        return out

    def set_checked(self, iid, on, value=None):
        """For tests and keyboard users: check / uncheck one item (value: edit the number)."""
        chk, spin, _r, _it = self.rows[iid]
        if chk is not None:
            chk.set_active(on)
        if spin is not None and value is not None:
            spin.set_value(value)
        self._deps()

    def _run(self):
        sel = self.selected()
        self.close()
        self.on_run(sel)

    def _reject(self):
        self.close()
        if self.on_reject:
            self.on_reject()
