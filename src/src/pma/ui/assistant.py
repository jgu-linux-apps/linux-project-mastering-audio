"""Smart Project Assistant – a small header-bar button with a badge (open steps) and a popover:
what is done, what needs attention, the next step with one click. Runs only existing features."""
import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..engine import assistant as A  # noqa: E402
from ..i18n import tr  # noqa: E402
from .. import log as L  # noqa: E402

ICON = {"error": "dialog-error-symbolic", "warn": "dialog-warning-symbolic", "todo": "go-next-symbolic",
        "info": "dialog-information-symbolic", "ok": "emblem-ok-symbolic"}
AREA = {"vocal": "audio-input-microphone-symbolic", "album": "media-optical-symbolic",
        "project": "folder-symbolic"}


class AssistantButton(Gtk.MenuButton):
    def __init__(self, win):
        super().__init__(tooltip_text=tr("as_title"))
        self.win = win
        box = Gtk.Box(spacing=4)
        box.append(Gtk.Image(icon_name="starred-symbolic"))
        self.badge = Gtk.Label(visible=False)
        self.badge.add_css_class("caption-heading")
        box.append(self.badge)
        self.set_child(box)
        self.pop = Gtk.Popover()
        self.pop.set_size_request(460, -1)
        self.set_popover(self.pop)
        self.pop.connect("show", lambda *_: self.refresh(True))
        self.recs = []
        GLib.timeout_add(1500, self._tick)

    def _tick(self):
        try:
            self.refresh(self.pop.get_visible() and False)
        except Exception as e:  # noqa: BLE001 – asystent nigdy nie może zablokować aplikacji
            L.log(f"assistant: {e}", "error", tag="assistant")
        return True

    def refresh(self, rebuild=False):
        self.recs = A.assess(self.win.assistant_snapshot())
        n = A.badge(self.recs)
        self.badge.set_label(str(n))
        self.badge.set_visible(n > 0)
        worst = self.recs[0]["sev"] if self.recs else "ok"
        for c in ("error", "warning", "accent"):
            self.remove_css_class(c)
        if worst == "error":
            self.add_css_class("error")
        elif worst == "warn":
            self.add_css_class("warning")
        elif n:
            self.add_css_class("accent")
        if rebuild:
            self._build()

    def _build(self):
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(col, f"set_margin_{m}")(12)
        h = Gtk.Label(label=tr("as_title"), xalign=0)
        h.add_css_class("title-4")
        col.append(h)
        nxt = A.next_step(self.recs)
        if nxt:
            b = Gtk.Button()
            b.add_css_class("suggested-action")
            b.add_css_class("pill")
            lb = Gtk.Label(label=tr("as_next") + " " + self._text(nxt), wrap=True, xalign=0)
            b.set_child(lb)
            b.connect("clicked", lambda *_: self._run(nxt))
            col.append(b)
        else:
            ok = Gtk.Label(label=tr("as_all_done"), wrap=True, xalign=0)
            ok.add_css_class("dim-label")
            col.append(ok)
        lst = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lst.add_css_class("boxed-list")
        for r in self.recs:
            row = Gtk.Box(spacing=10)
            for m in ("top", "bottom", "start", "end"):
                getattr(row, f"set_margin_{m}")(8)
            row.append(Gtk.Image(icon_name=AREA.get(r["area"], AREA["project"])))
            ic = Gtk.Image(icon_name=ICON[r["sev"]])
            if r["sev"] == "error":
                ic.add_css_class("error")
            elif r["sev"] == "warn":
                ic.add_css_class("warning")
            elif r["sev"] == "ok":
                ic.add_css_class("success")
            row.append(ic)
            row.append(Gtk.Label(label=self._text(r), wrap=True, xalign=0, hexpand=True, max_width_chars=44))
            if r["action"]:
                b = Gtk.Button(label=tr("as_act_" + r["action"]), valign=Gtk.Align.CENTER)
                b.add_css_class("flat")
                b.connect("clicked", lambda *_b, r=r: self._run(r))
                row.append(b)
            lst.append(row)
        col.append(lst)
        rpb = Gtk.Button(label=tr("rp_project_btn"), halign=Gtk.Align.START)
        rpb.add_css_class("flat")
        rpb.connect("clicked", lambda *_: self._report())
        col.append(rpb)
        hint = Gtk.Label(label=tr("as_hint"), wrap=True, xalign=0, max_width_chars=56)
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        col.append(hint)
        self.pop.set_child(col)

    def _report(self):
        from ..engine import report as RP
        from .smart_report import SmartReport
        self.pop.popdown()
        nxt = A.next_step(self.recs)
        SmartReport(self.win, [RP.project(self.recs, tr)],
                    on_accept=(lambda _i: self.win.assistant_run(nxt["action"])) if nxt else None,
                    accept_label=tr("rp_next")).present()

    @staticmethod
    def _text(r):
        a = {k: (round(v, 1) if isinstance(v, float) else v) for k, v in r["args"].items()}
        return tr(r["key"], **a)

    def _run(self, r):
        self.pop.popdown()
        L.log(f"assistant: {r['action']} ({r['key']})", tag="assistant")
        GLib.idle_add(lambda: self.win.assistant_run(r["action"]) and False)
