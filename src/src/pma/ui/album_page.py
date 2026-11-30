"""Zakładka ALBUM: opcjonalny lekki mastering i normalizacja głośności gotowych utworów,
wykres płyty i odsłuch A/B z wyrównaną głośnością."""
import os
import threading
import traceback
import numpy as np

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import i18n  # noqa: E402
from ..engine import album_smart as AS  # noqa: E402
from ..engine import analysis as AN  # noqa: E402
from ..engine import jobs  # noqa: E402
from ..engine import master as M  # noqa: E402
from ..engine import normalize as N  # noqa: E402
from ..engine import refmatch as RM  # noqa: E402
from ..engine import report as RP  # noqa: E402
from ..i18n import count, num, tr  # noqa: E402
from . import common as C  # noqa: E402
from .ab_meter import ABMeter  # noqa: E402
from .abplayer import ABPlayer  # noqa: E402
from .album_chart import AlbumChart  # noqa: E402
from .spectrum import SpectrumView  # noqa: E402
from .. import log as L  # noqa: E402


_COMPACT_CSS = """
list.boxed-list > row.album-trow, row.album-trow, row.album-trow > box, row.album-trow box.header,
row.album-trow box.title { min-height: 0; }
list.boxed-list > row.album-trow > box.header { padding-top: 3px; padding-bottom: 3px; min-height: 0; }
list.boxed-list > row.album-trow > box.header > box.title { padding: 0; margin: 0; min-height: 0; }
row.album-trow label.title { font-size: 0.9em; }
row.album-trow label.subtitle { font-size: 0.8em; }
row.album-trow button { min-height: 24px; min-width: 24px; padding: 0; margin: 0; }
.step-num { min-width: 22px; min-height: 22px; border-radius: 999px; font-size: 0.8em; font-weight: bold;
            background: alpha(currentColor, 0.1); }
"""
_css_done = []


def _compact_css():
    """1.0: zwarta lista i numery kroków – priorytet ponad motywami (APPLICATION + 2)."""
    if _css_done:
        return
    p = Gtk.CssProvider()
    p.load_from_string(_COMPACT_CSS)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
    _css_done.append(p)


class ATrack:
    def __init__(self, path):
        self.path = path
        self.info = None
        self.row = None
        self.spin = None
        self.ok_icon = None
        self.fixed = None            # poprawiona kopia z Mastering Doctor (cache) – oryginał nietknięty
        self.recipe = None
        self.dr_icon = None
        self.source = None           # 0.29: dict(kind="vocals", fp, slot, name…) – miks przekazany z VOCALS


class AlbumPage(Gtk.Box):
    def __init__(self, win, executor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        _compact_css()
        self.win = win
        self.ex = executor
        self.tracks = []
        self.cover = None
        self.busy = False
        self.results = None          # wyniki ostatniej normalizacji (lista dict info/stats/files)
        self.results_key = None      # ustawienia, z którymi powstały – wykres pokazuje je tylko gdy się zgadzają
        self.ab_meters = {"a": ABMeter(), "b": ABMeter()}      # dwa mierniki obok siebie: A i B
        self._ab_key = None        # ustawienia, z którymi załadowano odsłuch (wyniki albo próbka)
        self._ab_stale = False
        self.ab = ABPlayer(on_state=self._ab_sync, on_level=self._ab_peak)
        self._curves = {}          # ścieżka -> krzywe głośności (liczone raz w procesie roboczym)
        self._ab_cur = None        # (krzywe A, krzywe B, gain A dB, gain B dB) bieżącego utworu
        self._ab_base = None       # (A, B, LUFS A, LUFS B) przed ewentualnym „odsłuchem po kodeku”
        self._codec_tok = 0
        self.reference = None      # pomiar utworu referencyjnego (dict z analysis.analyze_reference)
        self.ref_path = None
        self._spectra = {}         # ścieżka -> średnie widmo utworu (do porównania z referencją)
        self._ref_tok = 0
        self._sa = {}              # Smart Album: ścieżka (info.path) -> analiza utworu (album_smart.analyze_track)
        self._sa_pending = set()

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        self.stack.add_named(C.empty_page(tr("a_drop_title"), tr("a_drop_sub"), self.choose_files), "empty")
        self.stack.add_named(self._main(), "main")
        self.append(self.stack)
        self.bottom, self.status, self.progress, self.btn = C.bottom_bar(tr("normalize"), self.start)
        self.append(Gtk.Separator())
        self.append(self.bottom)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)
        self._update()
        GLib.timeout_add(100, self._ab_tick)

    # ================================================================ UI
    def _main(self):
        # dwie kolumny: lewa – utwory, wykres, odsłuch A/B; prawa – ustawienia i zapis.
        # Przy wąskim oknie (breakpoint w window.py) kolumny układają się jedna pod drugą.
        self.columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=40, homogeneous=True)
        self.columns.set_vexpand(False)       # rozciąganie wykresu kończy się na wysokości kolumn, nie okna
        for m in ("top", "bottom", "start", "end"):
            getattr(self.columns, f"set_margin_{m}")(28 if m in ("start", "end") else 12 if m == "top" else 0)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)      # wykres rozciąga się do dołu prawej kolumny
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=28, valign=Gtk.Align.START)
        self.columns.append(left)
        self.columns.append(right)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=28)
        outer.append(self.columns)
        self.ab_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)     # 1.0: odsłuch A/B pod wykresem (lewa kolumna)
        outer.set_margin_bottom(24)
        clamp = Adw.Clamp(maximum_size=3000, tightening_threshold=2600, child=outer)
        page = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=clamp)
        C.wheel_scrolls_page(page)
        tg = Adw.PreferencesGroup(title=tr("a_tracks"))      # 1.0: podpowiedź w dymku (mniej wysokości)
        tg.set_tooltip_text(tr("a_tracks_sub"))
        hb = Gtk.Box(spacing=4)
        for icon, tip, cb in (("list-add-symbolic", tr("add_files"), self.choose_files),
                              ("edit-clear-all-symbolic", tr("clear"), self.clear)):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
            b.add_css_class("flat")
            b.connect("clicked", lambda *_, cb=cb: cb())
            hb.append(b)
        tg.set_header_suffix(hb)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.list.connect("row-activated", lambda _l, row: self._track_clicked(row))   # 1.0: klik = odsłuch
        self.list.add_css_class("boxed-list")
        self.list.add_css_class("album-compact")
        # 1.0: zwarta lista – powyżej ~8 utworów przewija się wewnątrz karty, nie rozpycha strony
        self.list_sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                          max_content_height=8 * 42, child=self.list)
        tg.add(self.list_sw)
        left.append(tg)

        self.chart_group = Adw.PreferencesGroup(title=tr("chart_title"), visible=False)   # 1.0: opis w legendzie wykresu
        self.chart = AlbumChart()
        self.chart.set_content_height(140)            # 1.0: ok. 60% niższy niż dawniej (bez rozciągania)
        card = Gtk.Box()
        self.chart_card = card
        card.add_css_class("card")
        card.add_css_class("chart-card")
        for m in ("top", "bottom", "start", "end"):
            getattr(self.chart, f"set_margin_{m}")(8)
        card.append(self.chart)
        self.chart_group.add(card)
        left.append(self.chart_group)
        left.append(self.ab_holder)

        # 1.0: prawa kolumna = „Kroki płyty” – tryb pracy na górze, potem 5 zwijanych kroków w kolejności pracy
        mg = Adw.PreferencesGroup(title=tr("st_title"), description=tr("st_sub"))
        self.steps_group = mg
        self.step = {}
        for n, key in enumerate(("doctor", "ref", "master", "norm", "out"), 1):
            e = Adw.ExpanderRow(title=tr("st_" + key))
            e.add_css_class("album-step")
            num = Gtk.Label(label=str(n), valign=Gtk.Align.CENTER)
            num.add_css_class("step-num")
            e.add_prefix(num)
            self.step[key] = e
        self.master_row = Adw.ComboRow(title=tr("master_style"),
                                       model=Gtk.StringList.new([tr("mp_" + k) for k in M.ORDER]))
        # niewidoczny „bliźniak” przycisków z nagłówka „Utwory” – nagłówki i karty obu kolumn zaczynają się równo
        ghost = Gtk.Button(icon_name="list-add-symbolic", valign=Gtk.Align.CENTER, opacity=0, can_focus=False,
                           can_target=False)
        ghost.add_css_class("flat")
        mg.set_header_suffix(ghost)
        self.master_row.connect("notify::selected", lambda *_: self._refresh_rows())
        # 0.29 SMART AUTO (jeden utwór = pełny miks): tryb + przycisk; MANUAL = dotychczasowa praca
        self.auto_mode = "manual"
        self.auto_mode_row = Adw.ActionRow(title=tr("auto_mode_title"), subtitle=tr("auto_mode_album_sub"))
        modes = Gtk.Box(valign=Gtk.Align.CENTER)
        modes.add_css_class("linked")
        self.auto_btns, first = {}, None
        for key, lab, tip in (("manual", "auto_mode_manual", "auto_mode_manual_tip"),
                              ("auto", "auto_mode_auto", "auto_mode_album_tip"),
                              ("assisted", "auto_mode_assisted", "auto_mode_assisted_tip")):
            b = Gtk.ToggleButton(label=tr(lab), tooltip_text=tr(tip), active=(key == "manual"), group=first)
            first = first or b
            b.connect("toggled", lambda b, key=key: b.get_active() and self.set_auto_mode(key))
            self.auto_btns[key] = b
            modes.append(b)
        self.auto_mode_row.add_suffix(modes)
        self.auto_run_row = Adw.ActionRow(title=tr("auto_run"), subtitle=tr("auto_s_ready"), visible=False)
        rb = Gtk.Box(spacing=6)
        rb.append(Gtk.Image(icon_name="media-playback-start-symbolic"))
        rb.append(Gtk.Label(label=tr("auto_run_short")))
        self.auto_run_btn = Gtk.Button(child=rb, valign=Gtk.Align.CENTER, tooltip_text=tr("auto_run_album_tip"))
        self.auto_run_btn.add_css_class("suggested-action")
        self.auto_run_btn.connect("clicked", lambda *_: self.smart_auto())
        self.auto_cancel_btn = Gtk.Button(label=tr("cancel"), valign=Gtk.Align.CENTER, visible=False)
        self.auto_cancel_btn.connect("clicked", lambda *_: self.smart_auto_cancel())
        self.auto_scope = Gtk.DropDown.new_from_strings([tr("auto_scope_album"), tr("auto_scope_one")])
        self.auto_scope.set_valign(Gtk.Align.CENTER)
        self.auto_scope.set_tooltip_text(tr("auto_scope_tip"))
        self.auto_scope.connect("notify::selected", lambda *_: self._auto_refresh())
        self.auto_run_row.add_suffix(self.auto_scope)
        self.auto_run_row.add_suffix(self.auto_cancel_btn)
        self.auto_run_row.add_suffix(self.auto_run_btn)
        mg.add(self.auto_mode_row)
        mg.add(self.auto_run_row)
        se = self.step
        se["master"].add_row(self.master_row)
        self.pv_track_row = Adw.ComboRow(title=tr("pv_track"), subtitle=tr("pv_sub"))
        self.pv_track_row.connect("notify::selected", lambda *_: (self._pv_auto(), self._auto_refresh()))
        se["master"].add_row(self.pv_track_row)
        pv = Adw.ActionRow(title=tr("pv_play"))
        self.pv_btn = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text=tr("pv_play"))
        self.pv_btn.add_css_class("circular")
        self.pv_btn.add_css_class("suggested-action")
        self.pv_btn.connect("clicked", lambda *_: self.preview())
        self.pv_spin = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        pv.add_suffix(self.pv_spin)
        pv.add_suffix(self.pv_btn)
        pv.set_activatable_widget(self.pv_btn)
        self.pv_row = pv
        se["master"].add_row(pv)

        # krótkie nazwy na liście (bez ucinania „…”), pełny opis w podpisie wiersza
        self.target_row = Adw.ComboRow(title=tr("target"),
                                       model=Gtk.StringList.new([tr("tshort_" + k) for k in N.TARGET_ORDER]))
        self.target_row.set_selected(N.TARGET_ORDER.index("cd"))
        self.manual_row = Adw.SpinRow.new_with_range(N.MANUAL_RANGE[0], N.MANUAL_RANGE[1], 0.5)
        self.manual_row.set_title(tr("manual_lufs"))
        self.manual_row.set_subtitle(tr("manual_hint"))
        self.manual_row.set_digits(1)
        self.manual_row.set_value(float(i18n.load_settings().get("manual_lufs", N.MANUAL_DEFAULT)))
        self.manual_row.add_css_class("manual-row")
        self.manual_row.connect("notify::value", lambda *_: self._on_manual_lufs())
        self.mode_row = Adw.ComboRow(title=tr("mode"), model=Gtk.StringList.new([tr("mshort_" + m) for m in N.MODES]))
        for r in (self.target_row, self.mode_row):
            r.connect("notify::selected", lambda *_: self._refresh_rows())
        for r in (self.target_row, self.manual_row, self.mode_row):
            se["norm"].add_row(r)
        self._doctor_group()
        self._ref_group()

        o = se["out"]
        o.add = o.add_row
        self.wavq_row = Adw.ComboRow(title=tr("wav_quality"),
                                     model=Gtk.StringList.new([tr("wshort_cd"), tr("wshort_hires")]))
        self.wavq_row.connect("notify::selected", lambda *_: self.wavq_row.set_subtitle(
            tr("wdesc_cd" if self.wavq_row.get_selected() == 0 else "wdesc_hires")))
        self.wavq_row.set_subtitle(tr("wdesc_cd"))
        o.add(self.wavq_row)
        fr = Adw.ActionRow(title=tr("formats"))
        self.fmt = {}
        for k, label in (("wav", "WAV"), ("mp3", "MP3"), ("mp4", "MP4")):
            c = Gtk.CheckButton(label=label, active=(k == "wav"), valign=Gtk.Align.CENTER)
            self.fmt[k] = c
            fr.add_suffix(c)
        o.add(fr)
        self.artist_row = Adw.EntryRow(title=tr("artist"))
        self.album_row = Adw.EntryRow(title=tr("album"))
        o.add(self.artist_row)
        o.add(self.album_row)
        self.cover_row = Adw.ActionRow(title=tr("cover"), subtitle=tr("cover_none"), activatable=True)
        self.cover_img = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, visible=False)
        self.cover_img.set_size_request(44, 44)
        self.cover_img.add_css_class("cover-thumb")
        self.cover_rm = Gtk.Button(icon_name="edit-delete-symbolic", tooltip_text=tr("cover_remove"),
                                   valign=Gtk.Align.CENTER, visible=False)
        self.cover_rm.add_css_class("flat")
        self.cover_rm.connect("clicked", lambda *_: self.set_cover(None))
        self.cover_row.add_suffix(self.cover_img)
        self.cover_row.add_suffix(self.cover_rm)
        self.cover_row.connect("activated", lambda *_: self.choose_cover())
        o.add(self.cover_row)
        self.one_file_row = Adw.SwitchRow(title=tr("one_file"), subtitle=tr("one_file_sub"))
        o.add(self.one_file_row)
        self.gap_row = Adw.SpinRow.new_with_range(0, 10, 0.5)
        self.gap_row.set_title(tr("gap"))
        self.gap_row.set_subtitle(tr("gap_sub"))
        self.gap_row.set_digits(1)
        self.gap_row.set_value(2.0)
        self.xfade_row = Adw.SpinRow.new_with_range(0, 12, 0.5)
        self.xfade_row.set_title(tr("xfade"))
        self.xfade_row.set_subtitle(tr("xfade_sub"))
        self.xfade_row.set_digits(1)
        for r in (self.gap_row, self.xfade_row):
            o.add(r)
            self.one_file_row.bind_property("active", r, "visible", 0)
            r.set_visible(False)
        self.xfade_row.connect("notify::value", lambda *_: self.gap_row.set_sensitive(self.xfade_row.get_value() == 0))
        for key in ("doctor", "ref", "master", "norm", "out"):
            mg.add(se[key])
        right.append(mg)
        self._steps_sum = None
        self.ab_holder.append(self._ab_group())
        return page

    def _ab_group(self):
        g = Adw.PreferencesGroup(title=tr("ab_title"), description=tr("ab_sub"), visible=False)
        self.ab_group = g
        self.ab_track_row = Adw.ComboRow(title=tr("ab_track"))
        self.ab_track_row.connect("notify::selected", lambda *_: self._ab_load())
        g.add(self.ab_track_row)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.add_css_class("card")
        for m in ("top", "bottom", "start", "end"):
            getattr(card, f"set_margin_{m}")(0)
        row = Gtk.Box(spacing=12)
        for m in ("top", "start", "end"):
            getattr(row, f"set_margin_{m}")(12)
        self.ab_play = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text=tr("play"),
                                  valign=Gtk.Align.CENTER)
        self.ab_play.add_css_class("circular")
        self.ab_play.add_css_class("suggested-action")
        self.ab_play.connect("clicked", lambda *_: self.ab.toggle())
        sw = Gtk.Box(valign=Gtk.Align.CENTER)
        sw.add_css_class("linked")
        self.ab_a = Gtk.ToggleButton(label=tr("ab_a"))
        self.ab_b = Gtk.ToggleButton(label=tr("ab_b"), active=True, group=self.ab_a)
        for b, side in ((self.ab_a, "a"), (self.ab_b, "b")):
            b.add_css_class("ab-side")
            b.connect("toggled", lambda btn, side=side: btn.get_active() and self.ab.set_side(side))
            sw.append(b)
        self.ab_pos = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.1)
        self.ab_pos.set_hexpand(True)
        self.ab_pos.set_draw_value(False)
        self._ab_pos_h = self.ab_pos.connect("change-value", lambda _s, _c, v: (self.ab.seek(v), False)[1])
        self.ab_time = Gtk.Label(label="0:00 / 0:00")
        self.ab_time.add_css_class("numeric")
        for w in (self.ab_play, sw, self.ab_pos, self.ab_time):
            row.append(w)
        card.append(row)
        crow = Gtk.Box(spacing=10)
        for m in ("start", "end"):
            getattr(crow, f"set_margin_{m}")(12)
        clab = Gtk.Label(label=tr("codec_label"), xalign=0)
        clab.add_css_class("caption")
        clab.set_tooltip_text(tr("codec_tip"))
        self.codec_dd = Gtk.DropDown.new_from_strings([tr("codec_off")] + [AN.CODECS[k]["label"]
                                                                           for k in AN.CODEC_ORDER])
        self.codec_dd.set_tooltip_text(tr("codec_tip"))
        self.codec_dd.connect("notify::selected", lambda *_: self._ab_apply_codec())
        self.codec_spin = Gtk.Spinner(visible=False)
        self.codec_info = Gtk.Label(xalign=0, wrap=True, hexpand=True)
        self.codec_info.add_css_class("caption")
        for w in (clab, self.codec_dd, self.codec_spin):        # 1.0: kodek w wierszu odtwarzacza (mniej wysokości)
            row.append(w)
        crow.append(self.codec_info)
        self.codec_info.bind_property("label", crow, "visible", 0, lambda _b, v: bool(v))
        crow.set_visible(False)
        card.append(crow)
        meters = Gtk.Box(spacing=24, homogeneous=True)
        for m in ("start", "end"):
            getattr(meters, f"set_margin_{m}")(12)
        self.ab_meter_boxes = {}
        for side in ("a", "b"):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.append(self.ab_meters[side])
            lab = Gtk.Label(label=tr("ab_" + side))
            lab.add_css_class("caption-heading")
            col.append(lab)
            self.ab_meter_boxes[side] = col
            meters.append(col)
        # 1.0: mierniki + widmo zwinięte pod przyciskiem „Widmo” (karta mieści się na ekranie bez przewijania)
        self.ab_more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.ab_more.append(meters)
        self.ab_spec = SpectrumView(150)
        for m in ("start", "end"):
            getattr(self.ab_spec, f"set_margin_{m}")(12)
        self.ab_spec.set_tooltip_text(tr("spec_tip"))
        self.ab_more.append(self.ab_spec)
        self.ab_spec_diff = Gtk.Label(xalign=0, wrap=True)
        self.ab_spec_diff.add_css_class("caption")
        for m in ("start", "end"):
            getattr(self.ab_spec_diff, f"set_margin_{m}")(12)
        self.ab_more.append(self.ab_spec_diff)
        self.ab_more_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, child=self.ab_more,
                                        reveal_child=False)
        card.append(self.ab_more_rev)
        # dokładna głośność na żywo (EBU R128) – obie wersje, tak jak je słychać po wyrównaniu
        grid = Gtk.Grid(column_spacing=24, row_spacing=0, halign=Gtk.Align.CENTER)
        self.ab_vals = {}
        for c, side in enumerate(("a", "b"), 1):
            h = Gtk.Label(label=tr("ab_" + side), xalign=1)
            h.add_css_class("caption-heading")
            grid.attach(h, c, 0, 1, 1)
            self.ab_vals[side + "_h"] = h
        for r, key in enumerate(("m", "s", "i"), 1):
            lab = Gtk.Label(label=tr("ab_" + key), xalign=0)
            lab.add_css_class("caption")
            lab.add_css_class("dim-label")
            grid.attach(lab, 0, r, 1, 1)
            for c, side in enumerate(("a", "b"), 1):
                v = Gtk.Label(label="—", xalign=1, width_chars=11)
                v.add_css_class("numeric")
                v.add_css_class("lufs-value")
                if key == "s":
                    v.add_css_class("lufs-big")
                grid.attach(v, c, r, 1, 1)
                self.ab_vals[side + key] = v
        card.append(grid)
        # 0.28: „Wykres” – the same charts as in SMART REPORT, following this A/B player (heard side + position)
        self.ab_chart_btn = Gtk.ToggleButton(tooltip_text=tr("ch_ab_tip"))
        self.ab_more_btn = Gtk.ToggleButton(tooltip_text=tr("ab_more_tip"))
        mc = Gtk.Box(spacing=6)
        mc.append(Gtk.Image(icon_name="view-reveal-symbolic"))
        mc.append(Gtk.Label(label=tr("ab_more")))
        self.ab_more_btn.set_child(mc)
        self.ab_more_btn.connect("toggled", lambda b: self.ab_more_rev.set_reveal_child(b.get_active()))
        abtns = Gtk.Box(spacing=8, halign=Gtk.Align.START)
        for m in ("start", "end", "bottom"):
            getattr(abtns, f"set_margin_{m}")(12)
        abtns.append(self.ab_more_btn)
        abtns.append(self.ab_chart_btn)
        wc = Gtk.Box(spacing=6)
        wc.append(Gtk.Image(icon_name="utilities-system-monitor-symbolic"))
        wc.append(Gtk.Label(label=tr("ch_ab_btn")))
        self.ab_chart_btn.set_child(wc)
        self.ab_chart_btn.connect("toggled", self._ab_chart_toggled)
        card.append(abtns)
        self.ab_chart_panel = None
        self.ab_chart_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        for m in ("start", "end", "bottom"):
            getattr(self.ab_chart_rev, f"set_margin_{m}")(12)
        card.append(self.ab_chart_rev)
        self.ab_info = Gtk.Label(xalign=0, wrap=True)
        self.ab_info.add_css_class("caption")
        self.ab_info.add_css_class("dim-label")
        for m in ("bottom", "start", "end"):
            getattr(self.ab_info, f"set_margin_{m}")(12)
        card.append(self.ab_info)
        self.ab_card = card
        g.add(card)
        self.ab_stale_lbl = Gtk.Label(label=tr("ab_stale"), wrap=True, xalign=0, visible=False)
        self.ab_stale_lbl.add_css_class("ab-stale")
        g.add(self.ab_stale_lbl)
        return g

    # ================================================================ referencja
    def _ref_group(self):
        g = self.step["ref"]
        g.add = g.add_row
        g.set_subtitle(tr("ref_sub"))
        self.ref_row = Adw.ActionRow(title=tr("ref_none"), activatable=True)
        self.ref_row.add_prefix(Gtk.Image(icon_name="starred-symbolic"))
        self.ref_spin = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        self.ref_rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("remove"), valign=Gtk.Align.CENTER,
                                 visible=False)
        self.ref_rm.add_css_class("flat")
        self.ref_rm.connect("clicked", lambda *_: self.set_reference(None))
        self.ref_pick = Gtk.Button(label=tr("bk_choose"), valign=Gtk.Align.CENTER)
        self.ref_pick.connect("clicked", lambda *_: self.choose_reference())
        for w in (self.ref_spin, self.ref_rm, self.ref_pick):
            self.ref_row.add_suffix(w)
        self.ref_row.connect("activated", lambda *_: self.choose_reference())
        g.add(self.ref_row)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, visible=False)
        box.add_css_class("card")
        self.ref_box = box
        grid = Gtk.Grid(column_spacing=18, row_spacing=4, halign=Gtk.Align.CENTER)
        for m in ("top",):
            getattr(grid, f"set_margin_{m}")(12)
        self.ref_vals = {}
        for c, key in enumerate(("ref_col_ref", "ref_col_album", "ref_col_diff"), 1):
            h = Gtk.Label(label=tr(key), xalign=1)
            h.add_css_class("caption-heading")
            grid.attach(h, c, 0, 1, 1)
        for r, key in enumerate(("lufs", "lra", "tp", "low", "mid", "high", "crest", "width", "corr"), 1):
            lab = Gtk.Label(label=tr("ref_" + key), xalign=0)
            lab.add_css_class("caption")
            lab.add_css_class("dim-label")
            grid.attach(lab, 0, r, 1, 1)
            for c, col in enumerate(("ref", "album", "diff"), 1):
                v = Gtk.Label(label="—", xalign=1, width_chars=10)
                v.add_css_class("numeric")
                v.add_css_class("caption")
                grid.attach(v, c, r, 1, 1)
                self.ref_vals[key + col] = v
        box.append(grid)
        self.ref_spec = SpectrumView(150)
        for m in ("start", "end"):
            getattr(self.ref_spec, f"set_margin_{m}")(12)
        box.append(self.ref_spec)
        self.ref_hints = Gtk.Label(xalign=0, wrap=True)
        self.ref_hints.add_css_class("caption")
        for m in ("start", "end"):
            getattr(self.ref_hints, f"set_margin_{m}")(12)
        box.append(self.ref_hints)
        btns = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        for m in ("bottom", "end"):
            getattr(btns, f"set_margin_{m}")(12)
        self.ref_use_level = Gtk.Button(label=tr("ref_use_level"))
        self.ref_use_level.connect("clicked", lambda *_: self._ref_apply_level())
        self.ref_use_master = Gtk.Button(label=tr("ref_use_master"))
        self.ref_use_master.add_css_class("suggested-action")
        self.ref_use_master.connect("clicked", lambda *_: self._ref_apply_master())
        self.ref_cmp_btn = Gtk.Button(label=tr("rm_compare"), tooltip_text=tr("rm_compare_tip"))
        self.ref_cmp_btn.connect("clicked", lambda *_: self.ref_compare())
        btns.append(self.ref_cmp_btn)
        self.ref_match = Gtk.Button(label=tr("rm_analyze"), tooltip_text=tr("rm_analyze_tip"))
        self.ref_match.add_css_class("suggested-action")
        self.ref_match.connect("clicked", lambda *_: self.ref_match_analyze())
        btns.append(self.ref_match)
        btns.append(self.ref_use_level)
        btns.append(self.ref_use_master)
        box.append(btns)
        g.add(box)
        return g

    def _doctor_group(self):
        g = self.step["doctor"]
        g.add = g.add_row
        row = Adw.ActionRow(title=tr("dr_open"), subtitle=tr("dr_open_sub"), activatable=True)
        row.add_prefix(Gtk.Image(icon_name="dialog-information-symbolic"))
        b = Gtk.Button(label=tr("dr_analyze"), valign=Gtk.Align.CENTER)
        b.add_css_class("suggested-action")
        b.connect("clicked", lambda *_: self.doctor())
        row.add_suffix(b)
        row.connect("activated", lambda *_: self.doctor())
        g.add(row)
        hb = Gtk.Button(label=tr("dr_analyze"), valign=Gtk.Align.CENTER, tooltip_text=tr("dr_open_sub"))
        hb.add_css_class("flat")
        hb.connect("clicked", lambda *_: self.doctor())
        g.add_suffix(hb)                      # dostępne także przy zwiniętym kroku
        return g

    def _steps_refresh(self):
        """1.0: podsumowania zwiniętych kroków (podtytuły); tylko przy zmianie tekstu."""
        if not getattr(self, "step", None):
            return

        def pick(r):
            m, i = r.get_model(), r.get_selected()
            return m.get_string(i) if m is not None and 0 <= i < m.get_n_items() else ""
        nfix = sum(1 for t in self.tracks if t.fixed)
        fm = [k.upper() for k, c in self.fmt.items() if c.get_active()]
        norm = pick(self.target_row)
        if self.manual_row.get_visible():
            norm = f"{num(self.manual_row.get_value())} LUFS"
        sm = dict(doctor=tr("st_doc_fixed", n=nfix) if nfix else tr("dr_open_sub"),
                  ref=os.path.basename(self.ref_path) if self.ref_path else tr("ref_none"),
                  master=pick(self.master_row),
                  norm=f"{norm} · {pick(self.mode_row)}",
                  out=" + ".join(fm or ["—"]) + " · " + pick(self.wavq_row))
        if sm == self._steps_sum:
            return
        self._steps_sum = sm
        for k, v in sm.items():
            self.step[k].set_subtitle(C.esc(v))

    def doctor(self, start=0):
        from .doctor_dialog import DoctorDialog
        tracks = [t for t in self.tracks if t.info and not t.info.error]
        if not tracks or self.busy:
            self.win.toast(tr("dr_no_tracks"))
            return
        self.ab.stop()
        items = [dict(name=os.path.basename(t.path), path=t.path, fixed=t.fixed, track=t) for t in tracks]
        DoctorDialog(self.win, self.ex, items, "album", start, on_accept=self._doctor_accept).present()

    def _doctor_accept(self, item, fixed, recipe):
        """Akceptacja (fixed = plik) albo cofnięcie (None): utwór jest normalizowany z poprawionej kopii."""
        t = item["track"]
        if t not in self.tracks:
            return
        t.fixed, t.recipe = fixed, recipe
        self._doctor_reanalyze(t)

    def _doctor_reanalyze(self, t):
        t.info = None
        if t.spin:
            t.spin.set_visible(True)
            t.spin.set_spinning(True)
        if t.dr_icon:
            t.dr_icon.set_visible(bool(t.fixed))
        self._update()
        fut = self.ex.submit(N.analyze, t.fixed or t.path)
        fut.add_done_callback(lambda f, t=t: GLib.idle_add(self._analyzed, t, f))

    def choose_reference(self):
        C.open_audio_dialog(self.win, lambda paths: paths and self.set_reference(paths[0]))

    def set_reference(self, path):
        self._ref_tok += 1
        tok = self._ref_tok
        self.ref_path = path
        self.reference = None
        self._ref_cmp = None
        self.ref_box.set_visible(False)
        self.ref_rm.set_visible(bool(path))
        self.ref_pick.set_label(tr("bk_change") if path else tr("bk_choose"))
        if not path:
            self.ref_row.set_title(tr("ref_none"))
            self.ref_row.set_subtitle("")
            self.ref_spin.set_visible(False)
            return
        L.log(f"utwór referencyjny: {os.path.basename(path)}", tag="ui")
        self.ref_row.set_title(C.esc(os.path.basename(path)))
        self.ref_row.set_subtitle(tr("analyzing"))
        self.ref_spin.set_visible(True)
        self.ref_spin.set_spinning(True)
        fut = self.ex.submit(AN.analyze_reference, path)
        fut.add_done_callback(lambda f: GLib.idle_add(self._ref_done, tok, f))

    def _ref_done(self, tok, fut):
        if tok != self._ref_tok:
            return False
        try:
            self.reference = fut.result()
        except Exception as e:  # noqa: BLE001
            self.ref_spin.set_visible(False)
            self.ref_row.set_subtitle(f"⚠ {tr('analysis_failed')}: {C.esc(str(e)[:70])}")
            return False
        r = self.reference
        self.ref_row.set_subtitle(tr("track_meta", dur=C.fmt_dur(r["duration"]), lufs=r["lufs"], tp=r["true_peak"]))
        self._ref_refresh()
        return False

    def _ref_refresh(self):
        """Porównanie z referencją – liczy brakujące widma utworów albumu i odświeża kartę."""
        if not self.reference:
            return
        infos = self._infos()
        if not infos or any(t.info is None for t in self.tracks):
            self.ref_spin.set_visible(False)
            self.ref_box.set_visible(False)
            return
        todo = [i.path for i in infos if i.path not in self._spectra]
        if todo:
            self.ref_spin.set_visible(True)
            self.ref_spin.set_spinning(True)
            tok = self._ref_tok
            for pth in todo:
                self._spectra[pth] = None
                fut = self.ex.submit(AN.track_spectrum, pth)
                fut.add_done_callback(lambda f, pth=pth: GLib.idle_add(self._spec_done, tok, pth, f))
            return
        if any(self._spectra.get(i.path) is None for i in infos):
            return
        self.ref_spin.set_visible(False)
        r = self.reference
        cmp_ = AN.compare(r, infos, [self._spectra[i.path] for i in infos])
        self._ref_cmp = cmp_
        sign = lambda v: num(v, "+.1f")  # noqa: E731
        rows = (("lufs", r["lufs"], cmp_["lufs"], " LUFS"), ("lra", r["lra"], cmp_["lra"], " LU"),
                ("tp", r["true_peak"], cmp_["true_peak"], " dBTP"))
        for key, a, b, unit in rows:
            self.ref_vals[key + "ref"].set_label(num(a) + unit)
            self.ref_vals[key + "album"].set_label(num(b) + unit)
            self.ref_vals[key + "diff"].set_label(sign(b - a))
        ra, rr = AN.range_levels(cmp_["spectrum"]), AN.range_levels(r["spectrum"])
        for key in ("low", "mid", "high"):
            self.ref_vals[key + "ref"].set_label(sign(rr[key]) + " dB")
            self.ref_vals[key + "album"].set_label(sign(ra[key]) + " dB")
            self.ref_vals[key + "diff"].set_label(sign(cmp_["tone"][key]))
        pr = r.get("profile")                                 # 0.27 profile (older projects: re-analyzed)
        if pr:
            self.ref_vals["crestref"].set_label(num(pr["crest"]) + " dB")
            self.ref_vals["widthref"].set_label("mono" if pr["mono"] else f"{100 * pr['width']['mid']:.0f} %")
            self.ref_vals["corrref"].set_label(num(pr["corr"], "+.2f"))
        self.ref_spec.set_curves([dict(values=AN.tilt(r["spectrum"]).tolist(), role="ref", label=tr("ref_col_ref"),
                                       heard=True, dash=True),
                                  dict(values=AN.tilt(cmp_["spectrum"]).tolist(), role="album",
                                       label=tr("ref_col_album"), heard=True)], "rel")
        hints = [tr("hint_" + k, v=v) for k, v in cmp_["hints"]]
        hints.append(tr("hint_master", name=tr("mp_" + cmp_["master"])))
        self.ref_hints.set_text("\n".join("• " + h for h in hints))
        self.ref_use_master.set_label(tr("ref_use_master_n", name=tr("mp_" + cmp_["master"])))
        self.ref_use_master.set_sensitive(self._master() != cmp_["master"])
        self.ref_use_level.set_sensitive(abs(N.target_value(self._target(), self._manual()) - r["lufs"]) >= 0.25)
        self.ref_box.set_visible(True)

    def _spec_done(self, tok, pth, fut):
        try:
            self._spectra[pth] = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"widmo {os.path.basename(pth)}: {e}", "error", tag="ref")
            self._spectra.pop(pth, None)
            return False
        if tok == self._ref_tok and all(self._spectra.get(i.path) is not None for i in self._infos()):
            self._ref_refresh()
        return False

    def _ref_apply_level(self):
        if not self.reference:
            return
        lo, hi = N.MANUAL_RANGE
        self.target_row.set_selected(N.TARGET_ORDER.index("manual"))
        self.manual_row.set_value(max(lo, min(hi, round(self.reference["lufs"] * 2) / 2)))
        self.win.toast(tr("ref_level_set", lufs=self.manual_row.get_value()))

    # ---------------------------------------------------------------- Smart Reference Matching 0.27
    def ref_match_analyze(self):
        """Every song: plan -> render in memory -> re-check vs the Reference Track (pool). Then SMART REPORT;
        Apply renders the accepted recipe into the cache (Doctor mechanism) – the original is never touched."""
        r = self.reference
        tracks = [t for t in self.tracks if t.info and not t.info.error]
        if not r or not r.get("profile") or not tracks or self.busy:
            self.win.toast(tr("rm_need"))
            return
        if self.ref_path and any(os.path.abspath(t.path) == os.path.abspath(self.ref_path) for t in tracks):
            self.win.toast(tr("rm_ref_in_album"))
        self.ab.stop()
        self._rm_tok = getattr(self, "_rm_tok", 0) + 1
        tok, self._rm = self._rm_tok, {}
        master = self._master()
        character = master if master in RM.LOCKS else None
        self.ref_match.set_sensitive(False)
        self.progress.set_visible(True)
        self.progress.set_fraction(0)
        self.status.set_text(tr("rm_matching", done=0, total=len(tracks)))
        # memory-aware queue: a match renders the whole song in memory (~4.5 MB per second of audio), so only as
        # many songs run at once as the free RAM allows (always at least one); the next starts when one finishes
        longest = max((t.info.duration for t in tracks), default=60.0)
        slots = max(1, min(jobs.workers(), int(jobs._avail_mb() * 0.7 // max(300.0, RM.MB_PER_SECOND * longest))))
        self._rm_queue = list(tracks)
        L.log(f"smart dopasowanie: {len(tracks)} utworów, naraz {slots} (pamięć)", tag="ref")

        def submit_next():
            if tok != self._rm_tok or not self._rm_queue:
                return
            t = self._rm_queue.pop(0)
            base = t.recipe if t.fixed else None
            fut = self.ex.submit(RM.match_path, t.path, r["profile"], master, character, base)
            fut.add_done_callback(lambda f, t=t: GLib.idle_add(lambda: (self._rm_done(tok, t, f, len(tracks)),
                                                                        submit_next(), False)[2]))
        for _ in range(slots):
            submit_next()

    def ref_compare(self):
        """Analysis only (stage-3 comparison) of the current material against the Reference Track."""
        r = self.reference
        tracks = [t for t in self.tracks if t.info and not t.info.error]
        if not r or not r.get("profile") or not tracks or self.busy:
            self.win.toast(tr("rm_need"))
            return
        self._rm_tok = getattr(self, "_rm_tok", 0) + 1
        tok, res = self._rm_tok, {}
        self.progress.set_visible(True)
        self.progress.set_fraction(0)

        def done(t, fut):
            if tok != self._rm_tok:
                return False
            try:
                res[t] = fut.result()
            except Exception as e:  # noqa: BLE001
                res[t] = e
            self.progress.set_fraction(len(res) / len(tracks))
            self.status.set_text(tr("rm_progress", done=len(res), total=len(tracks)))
            if len(res) < len(tracks):
                return False
            self.progress.set_visible(False)
            self._update()
            ref, rn = r["profile"], os.path.basename(self.ref_path)
            reps = []
            for t in [t for t in self.tracks if t in res]:
                a = res[t]
                if isinstance(a, Exception):
                    reps.append(RP.reference_analysis(os.path.basename(t.path), None, ref, None, tr, rn, error=a))
                else:
                    reps.append(RP.reference_analysis(os.path.basename(t.path), a, ref, RM.compare(a, ref), tr, rn))
                    reps[-1]["charts"] = dict(before=t.fixed or t.path, ref=self.ref_path,
                                              before_label=tr("ch_song"), target=self._chart_target())
            from .smart_report import SmartReport
            SmartReport(self.win, reps, title=tr("rm_title")).present()
            return False
        for t in tracks:
            fut = self.ex.submit(RM.profile, t.info.path)
            fut.add_done_callback(lambda f, t=t: GLib.idle_add(done, t, f))

    def _rm_done(self, tok, t, fut, total):
        if tok != self._rm_tok:
            return False
        if t is not None:
            try:
                self._rm[t] = fut.result()
            except Exception as e:  # noqa: BLE001
                self._rm[t] = dict(error=e)
                L.log(f"refmatch: {e}", "error", tag="ref")
        done = len(self._rm)
        self.progress.set_fraction(done / total)
        self.status.set_text(tr("rm_matching", done=done, total=total))
        if done < total:
            return False
        self.progress.set_visible(False)
        self.ref_match.set_sensitive(True)
        self._update()
        ref, rn = self.reference["profile"], os.path.basename(self.ref_path)
        order = [t for t in self.tracks if t in self._rm]
        need = [t for t in order if self._rm[t].get("recipe") and "copy" not in self._rm[t]]
        if need:                                  # render the matched copies first – Before/After can be heard
            from ..engine import doctor as D
            left = [len(need)]

            def rendered(t, f):
                try:
                    self._rm[t]["copy"] = f.result()[0]
                except Exception as e:  # noqa: BLE001
                    self._rm[t]["copy"] = None
                    L.log(f"refmatch render: {e}", "error", tag="ref")
                left[0] -= 1
                if not left[0] and tok == self._rm_tok:
                    self._rm_done(tok, None, None, total)
                return False
            self.progress.set_visible(True)
            self.progress.pulse()
            for t in need:
                fut = self.ex.submit(D.fix_path, t.path, self._rm[t]["merged"], [])
                fut.add_done_callback(lambda f, t=t: GLib.idle_add(rendered, t, f))
            return False

        def listen(t):
            m = self._rm[t]
            if not m.get("copy"):
                return None
            return dict(a=t.fixed or t.path, b=m["copy"], a_lufs=m["before"]["lufs"], b_lufs=m["after"]["lufs"],
                        a_label=tr("rm_before"), b_label=tr("rm_after"))
        reps = [RP.reference_match(os.path.basename(t.path), self._rm[t], ref, tr, rn, listen(t)) for t in order]
        for t, rp in zip(order, reps):                     # 0.28: spectrum Before / After / Reference
            m = self._rm[t]
            rp["charts"] = dict(before=t.fixed or t.path, after=m.get("copy"), ref=self.ref_path,
                                before_label=tr("rm_before"), after_label=tr("rm_after"),
                                target=self._chart_target())
        profs = [self._rm[t]["before"] for t in order if "before" in self._rm[t]]
        if profs:
            cm, wm = float(np.mean([a["crest"] for a in profs])), float(np.mean([a["width"]["mid"] for a in profs]))
            co = float(np.mean([a["corr"] for a in profs]))
            self.ref_vals["crestalbum"].set_label(num(cm) + " dB")
            self.ref_vals["widthalbum"].set_label(f"{100 * wm:.0f} %")
            self.ref_vals["corralbum"].set_label(num(co, "+.2f"))
            self.ref_vals["crestdiff"].set_label(num(cm - ref["crest"], "+.1f"))
            self.ref_vals["widthdiff"].set_label(f"×{wm / (ref['width']['mid'] + 1e-6):.2f}" if not ref["mono"] else "—")
            self.ref_vals["corrdiff"].set_label(num(co - ref["corr"], "+.2f"))
        if not reps:
            return False
        from .smart_report import SmartReport
        any_fix = any(self._rm[t].get("recipe") for t in order)
        d = SmartReport(self.win, reps, title=tr("rm_title"),
                        on_accept=(lambda _i: self._rm_apply(order, d.include)) if any_fix else None,
                        on_reject=(lambda _i: None) if any_fix else None,
                        accept_label=tr("rm_apply"), reject_label=tr("rm_keep"))
        d.present()
        return False

    def _rm_apply(self, order, include):
        """Render the accepted recipes into the cache (doctor.fix_path) and use those copies; Undo restores."""
        from ..engine import doctor as D
        todo = [(t, self._rm[t]) for t, inc in zip(order, include)
                if inc and t in self.tracks and self._rm[t].get("recipe")]
        if not todo:
            return
        prev = [(t, t.fixed, t.recipe) for t, _r in todo]
        left = [len(todo)]

        def done(t, res, fut):
            try:
                out = fut.result()[0]
                if t in self.tracks:
                    t.fixed, t.recipe = out, res["merged"]
                    self._doctor_reanalyze(t)
            except Exception as e:  # noqa: BLE001
                L.log(f"refmatch apply: {e}", "error", tag="ref")
            left[0] -= 1
            if not left[0]:
                self._rm_toast(len(todo), prev)
            return False
        for t, res in todo:
            fut = self.ex.submit(D.fix_path, t.path, res["merged"], [])     # cached render -> instant
            fut.add_done_callback(lambda f, t=t, res=res: GLib.idle_add(done, t, res, f))

    def _rm_toast(self, n, prev):
        toast = Adw.Toast(title=tr("rm_applied", n=n), timeout=8, button_label=tr("rm_undo"))
        toast.connect("button-clicked", lambda *_: self._rm_undo(prev))
        self.win.toasts.add_toast(toast)

    def _rm_undo(self, prev):
        for t, fixed, recipe in prev:
            if t in self.tracks:
                t.fixed, t.recipe = fixed, recipe
                self._doctor_reanalyze(t)
        self.win.toast(tr("rm_undone"))

    def _ref_apply_master(self):
        cmp_ = getattr(self, "_ref_cmp", None)
        if cmp_:
            self.master_row.set_selected(M.ORDER.index(cmp_["master"]))

    # ================================================================ pliki
    def _on_drop(self, _t, value, *_):
        audio, png = C.collect_audio(value.get_files())
        if audio:
            self.add_files(audio)
        if png:
            self.set_cover(png)
        return True

    def choose_files(self):
        C.open_audio_dialog(self.win, self.add_files)

    def add_files(self, paths):
        if self.busy:
            return
        known = {t.path for t in self.tracks}
        new = [ATrack(p) for p in paths if p not in known]
        for t in new:
            L.log(f"dodano utwór {os.path.basename(t.path)}", tag="ui")
        if not new:
            return
        self.tracks = sorted(self.tracks + new, key=lambda t: os.path.basename(t.path).lower())
        self._rebuild()
        for t in new:
            fut = self.ex.submit(N.analyze, t.path)
            fut.add_done_callback(lambda f, t=t: GLib.idle_add(self._analyzed, t, f))
        self._update()

    # ================================================================ SMART AUTO (0.29) – jeden pełny miks
    def set_auto_mode(self, mode):
        self.auto_mode = mode
        if not self.auto_btns[mode].get_active():
            self.auto_btns[mode].set_active(True)
        self.auto_run_row.set_visible(mode in ("auto", "assisted"))
        self.auto_run_row.set_title(tr("asp_run_title") if mode == "assisted" else tr("auto_run"))
        self._auto_refresh()

    def _auto_track(self):
        tracks = self._pv_tracks()
        if not tracks:
            return None
        i = self.pv_track_row.get_selected()
        return tracks[i] if 0 <= i < len(tracks) else tracks[0]

    def _auto_album_mode(self):
        return len(self._pv_tracks()) > 1 and self.auto_scope.get_selected() == 0

    def _auto_refresh(self):
        t = self._auto_track() if hasattr(self, "pv_track_row") else None
        if getattr(self, "_auto_running", False):
            return
        if hasattr(self, "auto_scope"):
            self.auto_scope.set_visible(len(self._pv_tracks()) > 1)
        if t is not None and self._auto_album_mode():
            n = len(self._pv_tracks())
            done = getattr(self, "_auto_album_sig", None)
            if done and all(getattr(x, "auto_sig", None) == x.recipe for x in done if x in self.tracks) and \
                    any(getattr(x, "auto_sig", None) for x in done):
                txt = "✓ " + tr("auto_al_applied", n=sum(1 for x in done if x.auto_sig), total=n)
            else:
                txt = tr("auto_al_ready", n=n)
            self.auto_run_row.set_subtitle(C.esc(txt))
            self.auto_run_btn.set_sensitive(not self.busy)
            return
        if t is None:
            txt = tr("auto_a_need_track")
        elif getattr(t, "auto_sig", None) and t.recipe == t.auto_sig:
            txt = "✓ " + tr("auto_a_applied", name=os.path.basename(t.path))
        elif (t.source or {}).get("vauto", [0])[0]:
            txt = tr("auto_a_ready", name=os.path.basename(t.path)) + " · " + tr("ho_vauto", n=t.source["vauto"][0],
                                                                                  total=t.source["vauto"][1])
        else:
            txt = tr("auto_a_ready", name=os.path.basename(t.path))
            if len(self._pv_tracks()) > 1:
                txt += " · " + tr("auto_a_one")
        self.auto_run_row.set_subtitle(C.esc(txt))
        self.auto_run_btn.set_sensitive(t is not None and not self.busy)

    def smart_auto(self):
        """SMART AUTO dla utworu wybranego w „Próbce” (jeden utwór = pełny miks): Doctor + referencja (jeśli Twoja)
        + sprawdzenie celu głośności -> jeden plan, wspólny budżet EQ, weryfikacja, raport. Nic nie zmienia się
        przed „Akceptuj”; eksport startujesz sam."""
        from ..engine.intel.auto import mix as AM
        if self._auto_album_mode():
            return self.smart_auto_album()
        t = self._auto_track()
        if t is None or self.busy or getattr(self, "_auto_running", False):
            return
        if t.info is None:
            self.win.toast(tr("auto_a_wait"))
            return
        self.ab.stop()
        self._auto_running = True
        self._auto_gen = getattr(self, "_auto_gen", 0) + 1
        gen = self._auto_gen
        meta = dict(artist=self.artist_row.get_text(), album=self.album_row.get_text(), cover=self.cover)
        f = self.ex.submit(AM.run_track, t.path, self._master(), self._target(),
                           self._manual() if self._target() == "manual" else None, self._mode(), self.ref_path,
                           [k for k, c in self.fmt.items() if c.get_active()],
                           "cd" if self.wavq_row.get_selected() == 0 else "hires", meta,
                           self.one_file_row.get_active(), self.gap_row.get_value(), self.xfade_row.get_value(),
                           self._ab_codec(), os.path.basename(t.path), (t.source or {}).get("kind", "import"))
        self._auto_fut = f
        self.auto_run_btn.set_sensitive(False)
        self.auto_cancel_btn.set_visible(True)
        self.auto_run_row.set_subtitle(tr("auto_s_working"))
        self.progress.set_visible(True)
        self.status.set_text(tr("auto_a_job", name=os.path.basename(t.path)))
        pulse = GLib.timeout_add(150, lambda: (self.progress.pulse(), True)[1])
        f.add_done_callback(lambda fu: GLib.idle_add(self._auto_done, gen, t, fu, pulse))

    def smart_auto_cancel(self):
        self._auto_gen = getattr(self, "_auto_gen", 0) + 1
        st = getattr(self, "_auto_album_state", None)
        if st and self._auto_running:
            self._auto_album_drop(list(st["res"].values()))
        f = getattr(self, "_auto_fut", None)
        if f is not None:
            f.cancel()
        self._auto_end()
        self.auto_run_row.set_subtitle(tr("auto_s_cancelled"))
        self.win.toast(tr("auto_s_cancelled"))

    def _auto_end(self):
        self._auto_running = False
        self.auto_cancel_btn.set_visible(False)
        self.auto_run_btn.set_sensitive(True)
        if getattr(self, "_auto_pulse", None):
            GLib.source_remove(self._auto_pulse)
            self._auto_pulse = None
        self.progress.set_visible(False)
        self.status.set_text("")
        self._update()

    def _auto_done(self, gen, t, fu, pulse):
        GLib.source_remove(pulse)
        if gen != getattr(self, "_auto_gen", 0):
            return False                                    # anulowany – wynik odrzucony
        self._auto_end()
        from ..engine import report as RP
        from .smart_report import SmartReport
        try:
            r = fu.result()
        except Exception as e:  # noqa: BLE001
            r = dict(error=f"{type(e).__name__}: {e}", name=os.path.basename(t.path), path=t.path)
            L.log(f"SMART AUTO album: {e}", "error", tag="album")
        r["had_fix"] = bool(t.recipe)
        if self.auto_mode == "assisted":                     # SMART ASSISTED: show the plan first, nothing applied
            self._auto_album_state = dict(scans={}, res={t: r}, i=0, phase="done", tracks=[t], args=self._auto_args(),
                                          t0=GLib.get_monotonic_time(), char={})
            return self._assist_album(gen)
        rep = RP.mix_auto(os.path.basename(t.path), r, tr)
        rep.setdefault("charts", {})["target"] = self._chart_target()
        if self.ref_path and rep.get("charts"):
            rep["charts"]["ref"] = self.ref_path
        prev = r.get("after")

        def drop():
            if prev and not any(x.fixed == prev for x in self.tracks):
                try:
                    os.remove(prev)
                except OSError:
                    pass

        def accept(_i):
            from ..engine import doctor as D
            rec = r.get("recipe") or {}
            if t not in self.tracks or not rec:
                return False
            old = (t.fixed, t.recipe)
            fut = self.ex.submit(D.fix_path, t.path, rec, [])

            def applied(f):
                try:
                    out = f.result()[0]
                except Exception as e:  # noqa: BLE001
                    self.win.toast(str(e)[:120])
                    return False
                if t in self.tracks:
                    t.fixed, t.recipe = out, rec
                    t.auto_sig = rec
                    self._auto_hist_push((t, old, (out, rec)))
                    self._refresh_rows()
                    self._doctor_reanalyze(t)
                    drop()
                    self.win.toast(tr("auto_a_accepted"))
                    self._auto_refresh()
                return False
            fut.add_done_callback(lambda f: GLib.idle_add(applied, f))
            return False

        def reject(_i):
            drop()
            self.auto_run_row.set_subtitle(tr("auto_s_rejected"))
            self.win.toast(tr("auto_rejected"))
            return False
        ok = bool(r.get("recipe")) and r.get("after")
        d = SmartReport(self.win, [rep], on_accept=accept if ok else None, on_reject=reject if ok else None,
                        accept_label=tr("auto_accept"), reject_label=tr("auto_reject"))
        if not ok:
            d.connect("close-request", lambda *_: (drop(), False)[1])
            self.auto_run_row.set_subtitle(tr("auto_s_done"))
        else:
            self.auto_run_row.set_subtitle(tr("auto_s_result"))
        self._auto_dialog = d
        d.present()
        return False

    # ---------------------------------------------------------------- SMART AUTO – cały album (etap 5)
    def _auto_args(self):
        meta = dict(artist=self.artist_row.get_text(), album=self.album_row.get_text(), cover=self.cover)
        return (self._master(), self._target(), self._manual() if self._target() == "manual" else None, self._mode(),
                self.ref_path, [k for k, c in self.fmt.items() if c.get_active()],
                "cd" if self.wavq_row.get_selected() == 0 else "hires", meta, self.one_file_row.get_active(),
                self.gap_row.get_value(), self.xfade_row.get_value(), self._ab_codec())

    def smart_auto_album(self):
        """Cały album jednym przebiegiem, w kolejności z listy. Pamięć: zawsze JEDEN utwór naraz w puli
        (przejście 1: analiza wszystkich -> wspólny charakter albumu; przejście 2: SMART AUTO utworu po utworze).
        Nic nie zmienia się przed „Akceptuj” (cały album = jeden krok Ctrl+Z); Anuluj odrzuca cały przebieg."""
        from ..engine.intel.auto import mix as AM
        tracks = list(self.tracks)                         # kolejność użytkownika
        if self.busy or getattr(self, "_auto_running", False) or not tracks:
            return
        if any(t.info is None for t in tracks):
            self.win.toast(tr("auto_a_wait"))
            return
        self.ab.stop()
        self._auto_running = True
        self._auto_gen = getattr(self, "_auto_gen", 0) + 1
        gen = self._auto_gen
        args = self._auto_args()
        st = dict(scans={}, res={}, i=0, phase="scan", tracks=tracks, args=args, t0=GLib.get_monotonic_time())
        self._auto_album_state = st
        self.auto_run_btn.set_sensitive(False)
        self.auto_cancel_btn.set_visible(True)
        self.progress.set_visible(True)
        self._auto_album_next(gen)

    def _auto_album_next(self, gen):
        from ..engine.intel.auto import mix as AM
        st = self._auto_album_state
        if gen != getattr(self, "_auto_gen", 0):
            return False
        tracks = st["tracks"]
        n = len(tracks)
        if st["phase"] == "scan" and st["i"] >= n:
            if self.ref_path and "ref_keys" not in st:             # the user's reference = the only real evidence
                f = self.ex.submit(AM.ref_tone_keys, self.ref_path)  # of an intended album sound

                def got_ref(fu):
                    if gen != getattr(self, "_auto_gen", 0):
                        return False
                    try:
                        st["ref_keys"] = set(fu.result())
                    except Exception as e:  # noqa: BLE001
                        st["ref_keys"] = None
                        L.log(f"SMART AUTO album: reference: {e}", "error", tag="album")
                    self._auto_album_next(gen)
                    return False
                f.add_done_callback(lambda fu: GLib.idle_add(got_ref, fu))
                return False
            st["char"] = AM.album_character([st["scans"].get(t) for t in tracks if not (st["scans"].get(t) or {}).get("error")],
                                            st.get("ref_keys"))
            st["phase"], st["i"] = "run", 0
        if st["phase"] == "run" and st["i"] >= n:
            return self._auto_album_done(gen)
        t = tracks[st["i"]]
        step = st["i"] + (0 if st["phase"] == "scan" else n)
        self.progress.set_fraction(step / (2 * n))
        self.status.set_text(tr("auto_al_job_" + st["phase"], d=st["i"] + 1, n=n, name=os.path.basename(t.path)))
        self.auto_run_row.set_subtitle(C.esc(tr("auto_al_job_" + st["phase"], d=st["i"] + 1, n=n,
                                                name=os.path.basename(t.path))))
        if t not in self.tracks or (st["phase"] == "run" and (st["scans"].get(t) or {}).get("error")):
            if st["phase"] == "run":
                st["res"][t] = dict(error=(st["scans"].get(t) or {}).get("error", "removed"), name=os.path.basename(t.path),
                                    path=t.path)
            st["i"] += 1
            GLib.idle_add(self._auto_album_next, gen)
            return False
        a = st["args"]
        if st["phase"] == "scan":
            f = self.ex.submit(AM.album_scan, t.path, a[0])
        else:
            f = self.ex.submit(AM.run_track, t.path, *a, os.path.basename(t.path), (t.source or {}).get("kind", "import"),
                               AM.album_keep(st.get("char")))
        self._auto_fut = f

        def got(fu):
            if gen != getattr(self, "_auto_gen", 0):
                return False
            try:
                r = fu.result()
            except Exception as e:  # noqa: BLE001  – one bad song never stops the album
                r = dict(error=f"{type(e).__name__}: {e}"[:300], name=os.path.basename(t.path), path=t.path)
                L.log(f"SMART AUTO album: {os.path.basename(t.path)}: {e}", "error", tag="album")
            (st["scans"] if st["phase"] == "scan" else st["res"])[t] = r
            st["i"] += 1
            self._auto_album_next(gen)
            return False
        f.add_done_callback(lambda fu: GLib.idle_add(got, fu))
        return False

    def _auto_album_drop(self, results):
        for r in results:
            p_ = r.get("after")
            if p_ and not any(x.fixed == p_ for x in self.tracks):
                try:
                    os.remove(p_)
                except OSError:
                    pass

    def _auto_album_done(self, gen):
        from ..engine import report as RP
        from .smart_report import SmartReport
        st = self._auto_album_state
        self._auto_end()
        if self.auto_mode == "assisted" and not st.get("executed"):
            return self._assist_album(gen)
        tracks = st["tracks"]
        st["seconds"] = round((GLib.get_monotonic_time() - st["t0"]) / 1e6, 1)
        reps, rows = [], []
        for t in tracks:
            r = st["res"].get(t) or dict(error="?", name=os.path.basename(t.path), path=t.path)
            r["had_fix"] = bool(t.recipe)
            rp = RP.mix_auto(os.path.basename(t.path), r, tr)
            if self.ref_path and rp.get("charts"):
                rp["charts"]["ref"] = self.ref_path
            reps.append(rp)
            ck = (r.get("verify") or {}).get("checks") or r.get("checks") or {}
            rows.append(dict(name=os.path.basename(t.path), before=ck.get("before"), after=ck.get("after"),
                             changed=bool(r.get("after")), error=r.get("error"), status=(r.get("verify") or {}).get("status")))
        from ..engine.intel.auto import mix as AM
        cons = AM.album_consistency(rows)
        summ = RP.album_auto_summary(rows, cons, st.get("char") or {}, bool(self.ref_path), st["seconds"], tr)
        plan = {t: st["res"][t] for t in tracks if t in st["res"] and st["res"][t].get("after") and st["res"][t].get("recipe")}
        results = list(st["res"].values())

        def accept(_i):
            from ..engine import doctor as D
            todo = [(t, r) for t, r in plan.items() if t in self.tracks]
            if not todo:
                return False
            entries, left = [], [len(todo)]

            def applied(t, r, f):
                try:
                    out = f.result()[0]
                    entries.append((t, (t.fixed, t.recipe), (out, r["recipe"])))
                except Exception as e:  # noqa: BLE001
                    L.log(f"SMART AUTO album accept {os.path.basename(t.path)}: {e}", "error", tag="album")
                left[0] -= 1
                if not left[0]:
                    for t_, _old, new in entries:                        # all songs at once = one transaction
                        t_.fixed, t_.recipe = new
                        t_.auto_sig = new[1]
                    self._auto_album_sig = [t_ for t_, _o, _n in entries]
                    self._auto_hist_push(("album", tuple(entries)))
                    for t_, _o, _n in entries:
                        self._doctor_reanalyze(t_)
                    self.win.toast(tr("auto_al_accepted", n=len(entries)))
                    self._refresh_rows()
                    self._auto_refresh()
                return False
            for t, r in todo:                                          # copies already in the Doctor cache -> instant
                fut = self.ex.submit(D.fix_path, t.path, r["recipe"], [])
                fut.add_done_callback(lambda f, t=t, r=r: GLib.idle_add(applied, t, r, f))
            return False

        def reject(_i):
            self._auto_album_drop(results)
            self.auto_run_row.set_subtitle(tr("auto_s_rejected"))
            self.win.toast(tr("auto_rejected"))
            return False
        ok = bool(plan)
        d = SmartReport(self.win, [summ] + reps, on_accept=accept if ok else None, on_reject=reject if ok else None,
                        accept_label=tr("auto_al_accept"), reject_label=tr("auto_reject"))
        if not ok:
            d.connect("close-request", lambda *_: (self._auto_album_drop(results), False)[1])
        self.auto_run_row.set_subtitle(tr("auto_s_result") if ok else tr("auto_s_done"))
        self._auto_dialog = d
        d.present()
        return False

    # ---------------------------------------------------------------- SMART ASSISTED (etap 6)
    def _assist_album(self, gen):
        """Plan per song and per operation (Doctor / Reference / loudness), nothing applied yet."""
        from ..engine import report as RP
        from .assisted_plan import AssistedPlan
        st = self._auto_album_state
        groups = []
        for t in st["tracks"]:
            r = st["res"].get(t) or {}
            name = os.path.basename(t.path)
            items = []
            if r.get("error"):
                items.append(dict(id=f"e:{name}", info=True, text=tr("auto_al_err")))
            else:
                v = (r.get("verify") or {}).get("status")
                ok_ = v == "verified"
                for p in r.get("pieces") or []:
                    who = tr("auto_by_ref") if p["step"] == "refmatch" else tr("auto_by_doctor")
                    o = dict(action=p["action"], zone=p["zone"], amount=p["amount"])
                    dep_note = tr("asp_dep_doctor_zone") if p["step"] == "doctor_fix" and p["action"] == "eq" and any(
                        x["reason"] == "auto_ref_same_zone" and x["zone"] == p["zone"] for x in r["summary"]["operations"]) else None
                    items.append(dict(id=f"o:{name}:{p['op']}", text=f"{who}: {RP._op_text(o, tr)}",
                                      why=tr("asp_op_why_" + ("ref" if p["step"] == "refmatch" else "doc")), safe=ok_,
                                      risk=dep_note or (None if ok_ else tr("asp_risk_verify"))))
                for x in r["summary"]["operations"]:
                    if x["status"] == "skipped":
                        who = tr("auto_by_ref") if x["step"] == "refmatch" else tr("auto_by_doctor")
                        items.append(dict(id=f"s:{name}:{len(items)}", info=True,
                                          text=f"{who}: {RP._op_text(x, tr)} – {RP.auto_reason(x['reason'], tr)}"))
                lo = r.get("loud") or {}
                if lo:
                    items.append(dict(id=f"l:{name}", info=True, text=tr("auto_loud", t=lo["target"], g=f"{lo['gain']:+.1f}", c=lo["ceiling"])))
                if not r.get("pieces"):
                    items.append(dict(id=f"n:{name}", info=True, text=tr("asp_song_nothing")))
                rec = tr("asp_rec_listen") if r.get("pieces") and not ok_ else (tr("asp_rec_ok") if r.get("pieces") else tr("asp_rec_none"))
                items.append(dict(id=f"r:{name}", info=True, text=rec))
            groups.append(dict(title=name, subtitle="", items=items))
        if st.get("char"):
            g = []
            for k, v in st["char"].items():
                g.append(dict(id=f"ch:{k}", info=True, text=tr({"character": "auto_al_character", "problem": "auto_al_problem",
                                                                  "uncertain": "auto_al_uncertain"}[v["kind"]], z=tr("drk_" + k))))
            groups.insert(0, dict(title=tr("asp_album_level"), subtitle="", items=g))

        def run(sel):
            self._assist_album_execute(gen, sel)

        def reject():
            self._auto_album_drop(list(st["res"].values()))
            self.auto_run_row.set_subtitle(tr("asp_s_rejected"))
            self.win.toast(tr("asp_rejected"))
        d = AssistedPlan(self.win, tr("asp_title_album"), tr("asp_intro"), groups, run, reject)
        self._assist_dialog = d
        self.auto_run_row.set_subtitle(tr("asp_s_plan"))
        d.present()
        return False

    def _assist_album_execute(self, gen, sel):
        """Render ONLY the approved operations of each song (one song at a time), verify, then the usual report."""
        from ..engine.intel.auto import mix as AM
        st = self._auto_album_state
        todo = []
        for t in st["tracks"]:
            r = st["res"].get(t) or {}
            if r.get("error") or not r.get("pieces"):
                continue
            name = os.path.basename(t.path)
            chosen = [p for p in r["pieces"] if sel.get(f"o:{name}:{p['op']}")]
            r["decided"] = [p["op"] for p in chosen]
            if len(chosen) == len(r["pieces"]):
                continue                                         # the verified full plan – nothing to render again
            if r.get("after") and not any(x.fixed == r["after"] for x in self.tracks):
                try:
                    os.remove(r["after"])
                except OSError:
                    pass
            r.update(after=None, recipe={})
            if chosen:
                todo.append((t, r, AM.join_pieces(chosen)))
        st["executed"] = True
        self._auto_running = True
        self.auto_cancel_btn.set_visible(True)
        self.progress.set_visible(True)

        def nxt(i):
            if gen != getattr(self, "_auto_gen", 0):
                return False
            if i >= len(todo):
                self._auto_running = False
                return self._auto_album_done(gen)
            t, r, rec = todo[i]
            self.status.set_text(tr("asp_job", d=i + 1, n=len(todo)))
            self.progress.set_fraction(i / max(1, len(todo)))
            f = self.ex.submit(AM.render_choice, t.path, rec, os.path.basename(t.path))

            def got(fu):
                if gen != getattr(self, "_auto_gen", 0):
                    return False
                try:
                    v = fu.result()
                    r.update(after=v["after"], recipe=v["recipe"], lufs_after=v.get("lufs_after"))
                    r["verify"] = dict(v["verify"], checks=(v["verify"].get("checks") or (r.get("verify") or {}).get("checks")))
                except Exception as e:  # noqa: BLE001
                    r.update(error=str(e)[:200], after=None, recipe={})
                return nxt(i + 1)
            f.add_done_callback(lambda fu: GLib.idle_add(got, fu))
            return False
        nxt(0)

    # Ctrl+Z / Ctrl+Y w ALBUM: tylko przebiegi SMART AUTO (cała transakcja jednego utworu naraz)
    def _auto_hist_push(self, entry):
        self._auto_undo = getattr(self, "_auto_undo", [])
        self._auto_undo.append(entry)
        self._auto_redo = []

    def history(self, act):
        """-> True when something was undone/redone."""
        src = getattr(self, "_auto_undo" if act == "undo" else "_auto_redo", [])
        dst_name = "_auto_redo" if act == "undo" else "_auto_undo"
        while src:
            e = src.pop()
            group = e[1] if e[0] == "album" else (e,)
            live = [(t, a, b) for t, a, b in group if t in self.tracks]
            if not live:
                continue
            for t, a, b in live:
                t.fixed, t.recipe = (a if act == "undo" else b)
            setattr(self, dst_name, getattr(self, dst_name, []) + [e])
            for t, _a, _b in live:
                self._doctor_reanalyze(t)
            self.win.toast(tr("auto_a_undone" if act == "undo" else "auto_a_redone"))
            self._auto_refresh()
            return True
        self.win.toast(tr("tl_nothing_" + act))
        return False

    # ================================================================ VOCALS -> ALBUM (0.29)
    def receive_mix(self, path, info):
        """Miks przekazany z VOCALS: jeden utwór. Ponowne przekazanie tego samego projektu (ten sam „slot”) podmienia
        utwór w miejscu – bez duplikatów; korekty Doctora / SMART dla starej wersji nie przechodzą na nową."""
        if self.busy:
            return
        old = next((t for t in self.tracks if t.source and t.source.get("slot") == info.get("slot")), None)
        if old is not None:
            self.ab.stop()
            i = self.tracks.index(old)
            nt = ATrack(path)
            nt.source = dict(info)
            self.tracks[i] = nt
            self.results = None
            self._rebuild()
            fut = self.ex.submit(N.analyze, path)
            fut.add_done_callback(lambda f, t=nt: GLib.idle_add(self._analyzed, t, f))
            self._update()
        else:
            self.add_files([path])
            for t in self.tracks:
                if t.path == path:
                    t.source = dict(info)
        self._refresh_rows()

    def _source_note(self, t):
        if not t.source or t.source.get("kind") != "vocals":
            return ""
        cur = None
        v = getattr(self.win, "vocal", None)
        if v is not None and getattr(v, "handoff_slot", None) == t.source.get("slot"):
            spec, cur = v.handoff_spec()
            if spec is None:
                cur = None
        if cur and cur != t.source.get("fp"):
            return "⚠ " + tr("ho_stale")
        va = t.source.get("vauto") or [0, 0]
        return tr("ho_source") + (" · " + tr("ho_vauto", n=va[0], total=va[1]) if va[0] else "")

    def source_stale(self, t):
        return self._source_note(t).startswith("⚠")

    def remove(self, t):
        if not self.busy:
            self.tracks.remove(t)
            self._rebuild()
            self._update()

    def _ab_chart_toggled(self, b):
        on = b.get_active()
        if on and self.ab_chart_panel is None:
            from .charts import ChartsPanel
            pa, pb = self.ab.paths or (None, None)
            self.ab_chart_panel = ChartsPanel(dict(before=pa, after=pb, before_label=tr("ab_a"),
                                                   after_label=tr("ab_b"), target=self._chart_target()),
                                              embedded=True)
            self.ab_chart_rev.set_child(self.ab_chart_panel)
        if self.ab_chart_panel is not None:
            if on:
                self.ab_chart_panel.bind_player(self.ab)
            else:
                self.ab_chart_panel.unbind()
            self.ab_chart_panel.reveal(on)
        self.ab_chart_rev.set_reveal_child(on)

    def clear(self):
        if not self.busy:
            if getattr(self, "ab_chart_btn", None) is not None:
                self.ab_chart_btn.set_active(False)          # project closed -> charts + their timer released
            self.tracks = []
            self._auto_undo, self._auto_redo = [], []
            self.results = None
            self.ab.stop()
            self.ab_group.set_visible(False)
            self._rebuild()
            self._update()

    def _rebuild(self):
        self.list.remove_all()
        for n, t in enumerate(self.tracks, 1):
            row = Adw.ActionRow(title=C.esc(os.path.basename(t.path)))
            row.add_css_class("album-trow")
            row.set_activatable(True)
            row.set_tooltip_text(tr("a_row_listen"))
            num = Gtk.Label(label=f"{n:02d}", width_chars=3)
            num.add_css_class("dim-label")
            num.add_css_class("numeric")
            row.add_prefix(num)
            t.spin = Gtk.Spinner(spinning=t.info is None, visible=t.info is None, valign=Gtk.Align.CENTER)
            t.ok_icon = Gtk.Image(icon_name="emblem-ok-symbolic", visible=False)
            t.ok_icon.add_css_class("badge-ok")
            t.dr_icon = Gtk.Image(icon_name="emblem-system-symbolic", visible=bool(t.fixed),
                                  tooltip_text=tr("dr_badge"))
            rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("remove"), valign=Gtk.Align.CENTER)
            rm.add_css_class("flat")
            rm.connect("clicked", lambda *_, t=t: self.remove(t))
            for w in (t.dr_icon, t.spin, t.ok_icon, rm):
                row.add_suffix(w)
            t.row = row
            self.list.append(row)
        self.list_sw.set_min_content_height(min(len(self.tracks), 8) * 42)
        self._refresh_rows()

    def _analyzed(self, t, fut):
        try:
            t.info = fut.result()
        except Exception as e:  # noqa: BLE001
            t.info = N.NormInfo(t.path, error=str(e))
        if t not in self.tracks:            # late result of a song from before "open project" – ignore it, do not take
            return False                    # the new song's pending Doctor / SMART AUTO recipe (0.29 fix)
        rec = getattr(self, "_doctor_pending", {}).pop(t.path, None)
        if rec and not t.fixed and not t.info.error:          # projekt: odtwórz poprawki Doctora (z cache)
            from ..engine import doctor as D
            keys = []
            fut2 = self.ex.submit(D.fix_path, t.path, rec, keys)
            fut2.add_done_callback(lambda f, t=t, rec=rec: GLib.idle_add(self._doctor_restored, t, rec, f))
        if t.spin:
            t.spin.set_spinning(False)
            t.spin.set_visible(False)
        self._refresh_rows()
        self._update()
        return False

    def _doctor_restored(self, t, rec, fut):
        try:
            out = fut.result()[0]
        except Exception as e:  # noqa: BLE001
            L.log(f"doctor: {e}", "error", tag="doctor")
            return False
        if t in self.tracks:
            t.fixed, t.recipe = out, rec
            self._doctor_reanalyze(t)
        return False

    def _chart_target(self):
        """Export target of the album (setting) for the charts' Loudness tab."""
        try:
            return dict(lufs=N.target_value(self._target(), self._manual()), tp=N.ceiling(self._target(), self._manual()))
        except Exception:  # noqa: BLE001
            return None

    def _target(self):
        return N.TARGET_ORDER[self.target_row.get_selected()]

    def _manual(self):
        return self.manual_row.get_value()

    def _on_manual_lufs(self):
        s = i18n.load_settings()
        s["manual_lufs"] = self._manual()
        i18n.save_settings(s)
        self._refresh_rows()

    def _mode(self):
        return N.MODES[self.mode_row.get_selected()]

    def _master(self):
        return M.ORDER[self.master_row.get_selected()]

    def _key(self):
        return (self._target(), self._manual() if self._target() == "manual" else None, self._mode(), self._master(),
                tuple(t.path for t in self.tracks))

    # ================================================================ Smart Album Mastering
    def _smart_kick(self):
        """Analiza utworów do Smart Album (w tle, raz na plik) – tylko gdy wybrany jest mastering „Smart”."""
        if self._master() != "smart":
            return
        for t in self.tracks:
            i = t.info
            if i and not i.error and i.path not in self._sa and i.path not in self._sa_pending:
                self._sa_pending.add(i.path)
                fut = self.ex.submit(AS.analyze_track, i.path)
                fut.add_done_callback(lambda f, pth=i.path: GLib.idle_add(self._smart_done, pth, f))
                self._sa_total = getattr(self, "_sa_total", 0) + 1
        self._smart_progress()

    def _smart_progress(self):
        """Smart Album analysis runs in the background – show it in the bottom bar (SMART REPORT standard)."""
        if self.busy:
            return
        total = getattr(self, "_sa_total", 0)
        if not self._sa_pending:
            if total:
                self._sa_total = 0
                self.progress.set_visible(False)
                self._update()
            return
        done = total - len(self._sa_pending)
        self.progress.set_visible(True)
        self.progress.set_fraction(done / total if total else 0)
        self.status.set_text(tr("sa_progress", done=done, total=total))

    def _smart_done(self, pth, fut):
        self._sa_pending.discard(pth)
        try:
            self._sa[pth] = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"smart album: {e}", "error", tag="album")
        self._refresh_rows()
        self._smart_progress()
        if not self._sa_pending:
            self._pv_auto()                 # styl Smart: próbka czekała na plan
        return False

    def _smart_base(self):
        cmp_ = getattr(self, "_ref_cmp", None)
        return cmp_["master"] if self.reference and cmp_ and cmp_.get("master") in M.PRESETS else None

    def _smart_plan(self, analyses=None):
        """(plan, target, analizy) albo None, gdy analiza jeszcze trwa."""
        infos = self._infos()
        if analyses is None:
            if not infos or any(i.path not in self._sa for i in infos):
                return None
            analyses = [self._sa[i.path] for i in infos]
        done = {t.info.path for t in self.tracks if t.info and t.fixed and (t.recipe or {}).get("refmatch")}
        plan, target = AS.plan_album(analyses, self.reference, self._smart_base(), done)
        return plan, target, analyses

    @staticmethod
    def _smart_note(notes):
        if not notes:
            return tr("sa_row_fits")
        parts = []
        for kind, k, g, _d in notes:
            parts.append(f"{tr('sa_z_' + k)} {g:+.1f} dB" if kind == "eq" else tr("sa_row_" + kind))
        return " · ".join(parts)

    def _refresh_rows(self):
        self._smart_kick()
        sp = self._smart_plan() if self._master() == "smart" else None
        infos = [t.info for t in self.tracks if t.info and not t.info.error]
        pl = N.plan(infos, self._target(), self._mode(), self._manual()) if infos and all(t.info for t in self.tracks) else {}
        for t in self.tracks:
            if not t.row:
                continue
            if t.info is None:
                t.row.set_subtitle(tr("analyzing"))
            elif t.info.error:
                t.row.set_subtitle(f"⚠ {tr('analysis_failed')}: {C.esc(t.info.error[:70])}")
            else:
                i = t.info
                s = tr("track_meta", dur=C.fmt_dur(i.duration), lufs=i.lufs, tp=i.true_peak)
                if i.path in pl:
                    kind, val = pl[i.path]                  # klucz = to, co idzie do normalizacji (kopia Doctora też)
                    db = val if kind == "gain" else val - (i.loud if kind == "loud" else i.lufs)
                    s += tr("change", db=db)
                if self._master() == "smart":
                    s += "\n" + ("Smart: " + C.esc(self._smart_note(sp[0][i.path][1])) if sp and i.path in sp[0]
                                 else tr("sa_row_wait"))
                src = self._source_note(t)
                if src:
                    s += "\n" + src
                if getattr(t, "auto_sig", None) and t.recipe == t.auto_sig:
                    s += "\n✓ " + tr("auto_a_applied_row")
                t.row.set_subtitle(s)
        ceil = N.ceiling(self._target(), self._manual())
        self.target_row.set_subtitle(tr("tdesc_" + self._target()) + " · " +
                                     tr("ceiling_info_loud" if ceil < N.CEILING_DBTP else "ceiling_info", ceil=ceil))
        self.manual_row.set_visible(self._target() == "manual")
        self._ab_check_stale()
        self.mode_row.set_subtitle(tr("mdesc_" + self._mode()))
        self.master_row.set_subtitle(tr(f"mp_{self._master()}_d"))
        self._refresh_chart(pl)
        if getattr(self, "reference", None):
            self._ref_refresh()

    def _refresh_chart(self, pl):
        """Po normalizacji (te same ustawienia) – zmierzone wartości; wcześniej – przewidywane."""
        target = N.target_value(self._target(), self._manual())
        if self.results and self.results_key == self._key():
            items = [dict(n=n, before=r["info"].lufs, after=r["stats"]["lufs"], lra_before=r["info"].lra,
                          lra_after=r["stats"]["lra"]) for n, r in enumerate(self.results, 1)]
            self.chart.set_data(items, target, True)
        elif pl:
            items = []
            for n, t in enumerate(self.tracks, 1):
                if t.info and t.info.path in pl:
                    i = t.info
                    items.append(dict(n=n, before=i.lufs, after=N.predicted_lufs(i, *pl[i.path]),
                                      lra_before=i.lra, lra_after=i.lra))
            self.chart.set_data(items, target, False)
        else:
            self.chart.set_data([], target, False)
        self.chart_group.set_visible(bool(self.chart.items))

    # ================================================================ okładka
    def choose_cover(self):
        dlg = Gtk.FileDialog(title=tr("cover"))
        flt = Gtk.FileFilter(name=tr("images_filter"))
        flt.add_suffix("png")
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        dlg.set_filters(store)

        def done(d, res):
            try:
                self.set_cover(d.open_finish(res).get_path())
            except GLib.Error:
                pass
        dlg.open(self.win, None, done)

    def set_cover(self, path):
        self.cover = path
        if path:
            self.cover_img.set_filename(path)
            self.cover_row.set_subtitle(C.esc(os.path.basename(path)))
        else:
            self.cover_row.set_subtitle(tr("cover_none"))
        self.cover_img.set_visible(bool(path))
        self.cover_rm.set_visible(bool(path))

    # ================================================================ normalizacja
    def _infos(self):
        return [t.info for t in self.tracks if t.info and not t.info.error]

    def _update(self):
        self.stack.set_visible_child_name("main" if self.tracks else "empty")
        self.bottom.set_visible(bool(self.tracks))
        analyzing = any(t.info is None for t in self.tracks)
        self.btn.set_sensitive(bool(self._infos()) and not analyzing and not self.busy)
        if not self.busy:
            if analyzing:
                self.status.set_text(tr("analyzing"))
            else:
                infos = self._infos()
                tot = sum(i.duration for i in infos)
                self.status.set_text(tr("count_dur", count=count(len(infos), "song"), dur=C.fmt_dur(tot))
                                     if infos else "")
                if self._sa_pending:                  # Smart analysis still running -> keep its progress text
                    self._smart_progress()
        self._pv_refresh()
        self.pv_btn.set_sensitive(self.pv_btn.get_sensitive() and not analyzing)

    def start(self):
        """Eksport: najpierw Smart Export Check (przed), raport + bezpieczne korekty ustawień, potem eksport."""
        formats = [k for k, c in self.fmt.items() if c.get_active()]
        if not formats:
            self.win.toast(tr("no_format"))
            return
        infos = self._infos()
        if not infos or self.busy:
            return
        from ..engine import export_qc as Q
        items = [(next((t.path for t in self.tracks if t.info is i), i.path), i) for i in infos]
        first = items[0][0]
        out_dir = os.path.join(os.path.dirname(first), "normalized")
        meta = dict(artist=self.artist_row.get_text().strip(), album=self.album_row.get_text().strip())
        wavq = "cd" if self.wavq_row.get_selected() == 0 else "hires"
        cover_px = None
        if self.cover and os.path.exists(self.cover):
            try:
                from gi.repository import GdkPixbuf
                _fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(self.cover)
                cover_px = (w, h) if w else None
            except Exception:  # noqa: BLE001
                cover_px = None
        self.busy = True
        self.status.set_text(tr("qc_busy"))
        self._update()
        fut = self.ex.submit(Q.pre_check, items, self._target(), self._mode(), self._manual(), formats, wavq, meta,
                             cover_px, self.one_file_row.get_active(), out_dir)
        fut.add_done_callback(lambda f: GLib.idle_add(self._pre_done, f))

    def _pre_done(self, fut):
        from ..engine import export_qc as Q
        self.busy = False
        self._update()
        try:
            found = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"export check: {e}", "error", tag="album")
            found = []
        self._pre_found = found
        fixes = [f["fix"] for f in found if f.get("fix")]
        needs = any(f["sev"] in ("warn", "fix") for f in found)
        if not needs:
            self._export()
            return False
        from ..engine import report as RP
        from .smart_report import SmartReport
        rp = RP.export_check(found, tr, "pre")
        warn = any(f["sev"] == "warn" for f in found)

        def go(_i):
            if fixes:
                self._apply_qc_fixes(fixes)
            self._export()
        self._qc_dialog = SmartReport(self.win, [rp], on_accept=go, on_reject=lambda _i: None,
                                      accept_label=tr("rp_export_fix") if fixes else tr("rp_export_anyway" if warn
                                                                                       else "rp_export_go"),
                                      reject_label=tr("rp_cancel"))
        self._qc_dialog.present()
        return False

    def _apply_qc_fixes(self, fixes):
        for key, val in fixes:
            if key == "wav_quality":
                self.wavq_row.set_selected(0 if val == "cd" else 1)
                f = next((f for f in self._pre_found if f.get("fix") == (key, val)), None)
                if f:
                    f["sev"] = "fix"
                    f["args"]["done"] = True
        L.log(f"export check: applied {fixes}", tag="album")

    def _export(self):
        formats = [k for k, c in self.fmt.items() if c.get_active()]
        infos = self._infos()
        if not infos or not formats:
            return
        pre = list(getattr(self, "_pre_found", []))
        first = next((t.path for t in self.tracks if t.info is infos[0]), infos[0].path)   # oryginał, nie kopia Doctora
        out_dir = os.path.join(os.path.dirname(first), "normalized")
        meta = dict(artist=self.artist_row.get_text().strip(), album=self.album_row.get_text().strip())
        wavq = "cd" if self.wavq_row.get_selected() == 0 else "hires"
        target, mode, cover, mkey, manual = self._target(), self._mode(), self.cover, self._master(), self._manual()
        one = self.one_file_row.get_active()
        gap, xfade = self.gap_row.get_value(), self.xfade_row.get_value()
        run_key = self._key()
        self.ab.stop()
        self.busy = True
        for t in self.tracks:
            t.ok_icon.set_visible(False)
        self.progress.set_fraction(0)
        self.progress.set_visible(True)
        self.status.set_text(tr("normalizing", done=0, total=len(infos)))
        self._update()

        def prog(idx, done, total):
            GLib.idle_add(self._progress, infos[idx].path, done, total)

        def work():
            try:
                sp = None
                mk = mkey
                if mkey == "smart":                    # analiza całego albumu (brakujące utwory) -> łańcuch dla każdego
                    GLib.idle_add(self.status.set_text, tr("sa_busy"))
                    have = dict(self._sa)
                    futs = {i.path: self.ex.submit(AS.analyze_track, i.path) for i in infos if i.path not in have}
                    for pth, f in futs.items():
                        have[pth] = f.result()
                    sp = self._smart_plan([have[i.path] for i in infos])
                    mk = {pth: pr for pth, (pr, _n) in sp[0].items()}
                res = jobs.normalize_album(self.ex, infos, target, mode, out_dir, formats, wavq, cover, meta, prog,
                                           master_key=mk, manual=manual)
                text = jobs.report_text(res, tr, target, mode, mkey, manual)
                self._post_sa = (sp[2], sp[0], sp[1]) if sp else None
                if sp:
                    text += "\n" + AS.report(res, sp[2], sp[0], sp[1], tr)
                text += "\n\n" + self._doctor_export_check(infos)
                img = None
                if one:
                    GLib.idle_add(self.status.set_text, tr("one_file_busy"))
                    img = self.ex.submit(jobs.album_single_file, res, out_dir, gap, xfade, wavq, meta,
                                         N.ceiling(target, manual), meta["album"] or tr("one_file_name")).result()
                    text += "\n\n" + tr("one_file_report", name=os.path.basename(img["path"]),
                                          cue=os.path.basename(img["cue"]), dur=C.fmt_dur(img["seconds"]),
                                          tp=img["true_peak"])
                GLib.idle_add(self.status.set_text, tr("qc_post_busy"))
                post = self._post_check(res, target, manual, wavq, meta, cover, img)
                self._post_found = post
                self._post_args = (res, target, manual, wavq, meta, cover, img)
                from ..engine import export_qc as Q
                text += "\n\n" + "\n".join(Q.report_lines(pre, tr, "qc_pre_head"))
                text += "\n\n" + "\n".join(Q.report_lines(post, tr, "qc_post_head"))
                self.results_key = run_key
                with open(os.path.join(out_dir, "raport.txt" if i18n.LANG == "pl" else "report.txt"), "w") as f:
                    f.write(text + "\n")
                GLib.idle_add(self._done, out_dir, res, text, None)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                GLib.idle_add(self._done, out_dir, None, None, str(e))
        threading.Thread(target=work, daemon=True).start()

    def smart_export_report(self, out_dir=None):
        from ..engine import report as RP
        from .smart_report import SmartReport
        post = getattr(self, "_post_found", None)
        if post is None:
            return
        rp = RP.export_check(post, tr, "post")
        reps = [rp]
        args = getattr(self, "_post_args", None)
        if args:
            src = {t.info.path: t.info.path for t in self.tracks if t.info}
            sa = getattr(self, "_post_sa", None)
            if sa:                                        # plain Smart Album: its decisions + tone spread Before/After
                try:
                    reps.append(RP.album_smart(args[0], sa[0], sa[1], sa[2], tr))
                except Exception as e:  # noqa: BLE001
                    L.log(f"smart album report: {e}", "error", tag="album")
            reps += RP.export_tracks(args[0], post, tr, src)
            for x, r_ in zip(args[0], reps[-len(args[0]):]):
                if r_.get("listen"):
                    r_["listen"].update(a_lufs=getattr(x["info"], "lufs", None), b_lufs=x["stats"].get("lufs"))
        d = (self.win.asst_done.get("export") or {}).get("out") or out_dir

        def recheck(_i):                                  # 0.29 stage 7: check the files again (nothing re-exported)
            if not args or self.busy:
                return True
            self.status.set_text(tr("qc_post_busy"))

            def work():
                try:
                    found = self._post_check(*args)
                except Exception as e:  # noqa: BLE001
                    found = [dict(key="post_undecodable", sev="warn", track=str(e)[:120], args={}, fix=None)]
                self._post_found = found
                def show():
                    self.status.set_text("")
                    self.smart_export_report(d)
                    return False
                GLib.idle_add(show)
            threading.Thread(target=work, daemon=True).start()
            return False
        SmartReport(self.win, reps, on_accept=(lambda _i: C.open_folder(self.win, d)) if d else None,
                    accept_label=tr("rp_open_folder"), on_reject=recheck if args else None,
                    reject_label=tr("rp_recheck")).present()

    def _post_check(self, res, target, manual, wavq, meta, cover, img):
        """Smart Export Check (po): każdy wygenerowany plik sprawdzony w puli procesów (wątek roboczy)."""
        from ..engine import export_qc as Q
        ceil = N.ceiling(target, manual)
        futs = []
        for r in res:
            i = r["info"]
            tags = dict(title=jobs.clean_title(i.path), artist=meta.get("artist", ""), album=meta.get("album", ""))
            src_fmt = Q.source_format(i.path)
            kind = "mono" if src_fmt[1] == 1 else ""
            for fmt, f in r["files"].items():
                futs.append(self.ex.submit(Q.check_file, f["path"], fmt, wavq, i.fs, i.duration,
                                           r["stats"]["lufs"], ceil, tags, cover, kind))
        out = []
        for fut in futs:
            try:
                fnd, _m = fut.result()
            except Exception as e:  # noqa: BLE001
                fnd = [dict(key="post_undecodable", sev="warn", track=str(e), args={}, fix=None)]
            out += fnd
        if img:
            out += Q.check_cue(dict(img, tracks=len(res)))
        n = sum(len(r["files"]) for r in res) + (2 if img else 0)
        if not any(f["sev"] == "warn" for f in out):
            out.insert(0, dict(key="post_ok", sev="ok", track=None, args=dict(n=n), fix=None))
        return out

    def _doctor_export_check(self, infos):
        """Kontrola jakości przy eksporcie (wątek roboczy): Mastering Doctor na materiale, który idzie do normalizacji."""
        from ..engine import doctor as D
        futs = [(i, self.ex.submit(D.check_path, i.path, "album")) for i in infos]
        lines = [tr("dr_export_head")]
        for i, fut in futs:
            try:
                _m, f, _r = fut.result()
            except Exception as e:  # noqa: BLE001
                lines.append(f"  {os.path.basename(i.path)}: {e}")
                continue
            if i.path.startswith(D.CACHE):          # kopia już poprawiona – reszta to świadomie ograniczona korekta
                f = [d for d in f if d["sev"] != "fix"]
            bad = [d for d in f if d["sev"] in ("fix", "warn")]
            name = os.path.basename(i.path)
            if not bad:
                lines.append(f"  ✓ {name}: {tr('dr_export_ok')}")
            for d in bad:
                lines.append(f"  {'!' if d['sev'] == 'warn' else '→'} {name}: {tr('drk_' + d['key'])} {d['value']}"
                             f" – {tr('dr_' + d['why'])}")
        return "\n".join(lines)

    def _progress(self, path, done, total):
        self.progress.set_fraction(done / total)
        self.status.set_text(tr("normalizing", done=done, total=total))
        for t in self.tracks:
            if t.path == path:
                t.ok_icon.set_visible(True)
        return False

    def _done(self, out_dir, res, text, err):
        self.busy = False
        self.progress.set_visible(False)
        self._update()
        if err:
            d = Adw.AlertDialog(heading=tr("error"), body=err)
            d.add_response("close", tr("close"))
            d.present(self.win)
            return False
        self.results = res
        self._last_text = text
        bad = sum(1 for f in getattr(self, "_post_found", []) if f["sev"] == "warn")
        self.win.assistant_note("export", None, key=self.win.album_export_key(), warn=bad, out=out_dir,
                                files=sum(len(r["files"]) for r in res))
        self._refresh_rows()
        self._ab_fill()
        self.win.app.notify(tr("done_title"), tr("notif_done", count=count(len(res), "song")))
        body = tr("done_body", count=count(len(res), "song"))
        bad = sum(1 for f in getattr(self, "_post_found", []) if f["sev"] == "warn")
        body += "\n\n" + (tr("qc_done_ok") if not bad else tr("qc_done_bad", n=bad))
        sq = jobs.squashed(res)
        if sq:
            body += tr("warn_squash", tracks=", ".join(f"{n:02d}" for n in sq))
        d = Adw.AlertDialog(heading=tr("done_title"), body=body)
        d.add_response("report", tr("show_report"))
        d.add_response("smart", tr("rp_menu"))
        d.add_response("close", tr("close"))
        d.add_response("open", tr("open_folder"))
        d.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("open")

        def resp(_d, r):
            if r == "open":
                C.open_folder(self.win, out_dir)
            elif r == "report":
                self.show_report(text)
            elif r == "smart":
                self.smart_export_report(out_dir)
        d.connect("response", resp)
        d.present(self.win)
        return False

    # ================================================================ A/B
    def _ab_fill(self):
        res = [r for r in (self.results or []) if r["files"]]
        self.ab_group.set_visible(bool(res))
        self.ab_group.set_description(tr("ab_sub"))
        self.ab_track_row.set_visible(True)
        self._ab_key = self.results_key
        self._ab_res = res
        names = [f"{n:02d} · {os.path.basename(r['info'].path)}" for n, r in enumerate(self.results or [], 1)
                 if r["files"]]
        self.ab_track_row.set_model(Gtk.StringList.new(names))
        if res:
            self.ab_track_row.set_selected(0)
            self._ab_load()

    def _ab_load(self):
        res = getattr(self, "_ab_res", None)
        i = self.ab_track_row.get_selected()
        if not res or i >= len(res):
            return
        r = res[i]
        f = r["files"]
        b = (f.get("wav") or f.get("mp4") or f.get("mp3"))["path"]
        self._ab_open_base(r["info"].path, b, r["info"].lufs, r["stats"]["lufs"])

    def _ab_open_base(self, a, b, a_lufs, b_lufs):
        self._ab_base = (a, b, a_lufs, b_lufs)
        self._ab_apply_codec()

    def _ab_codec(self):
        i = self.codec_dd.get_selected()
        return AN.CODEC_ORDER[i - 1] if 0 < i <= len(AN.CODEC_ORDER) else None

    def _ab_apply_codec(self):
        """B jak po kodowaniu w serwisie streamingowym: kodowanie i dekodowanie w tle, potem ta sama para A/B."""
        if not self._ab_base:
            return
        self._codec_tok += 1
        tok = self._codec_tok
        a, b, al, bl = self._ab_base
        codec = self._ab_codec()
        self.codec_info.remove_css_class("error")
        if not codec:
            self.codec_info.set_text("")
            self.codec_spin.set_visible(False)
            self._ab_open(a, b, al, bl)
            return
        self.codec_spin.set_visible(True)
        self.codec_spin.set_spinning(True)
        self.codec_info.set_text(tr("codec_busy"))
        fut = self.ex.submit(AN.codec_preview, b, codec)
        fut.add_done_callback(lambda f: GLib.idle_add(self._ab_codec_done, tok, f))

    def _ab_codec_done(self, tok, fut):
        if tok != self._codec_tok or not self._ab_base:
            return False
        self.codec_spin.set_visible(False)
        try:
            r = fut.result()
        except Exception as e:  # noqa: BLE001
            self.codec_info.set_text(f"⚠ {e}")
            return False
        a, _b, al, _bl = self._ab_base
        pos = self.ab.position()
        self._ab_open(a, r["path"], al, r["lufs"])
        if pos > 0:
            self.ab.seek(pos, now=True)
        over = r["true_peak"] > 0.0
        self.codec_info.set_text(tr("codec_over" if over else "codec_ok", name=r["label"], tp=r["true_peak"]))
        (self.codec_info.add_css_class if over else self.codec_info.remove_css_class)("error")
        return False

    def _ab_open(self, a, b, a_lufs, b_lufs):
        """Ładuje parę A/B (cały utwór po normalizacji albo 20-sekundową próbkę) z wyrównaną głośnością."""
        ga, gb, ref = ABPlayer.matched_gains(a_lufs, b_lufs)
        try:
            self.ab.load(a, b, ga, gb)
        except Exception as e:  # noqa: BLE001
            L.log(f"A/B: {e}", "error", tag="ab")
            self.win.toast(str(e))
            return
        self._ab_set_stale(False)
        for m in self.ab_meters.values():
            m.reset()
        self.ab_spec.reset()
        self.ab_spec_diff.set_text("")
        self.ab_info.set_text(tr("ab_files", a=a_lufs, b=b_lufs, d=abs(a_lufs - b_lufs)))
        self._ab_cur = None
        for v in self.ab_vals.values():
            if v.get_label() != tr("ab_a") and v.get_label() != tr("ab_b"):
                v.set_label("…")
        paths = (a, b)
        self._ab_gains = (ga, gb)
        todo = [p for p in paths if p not in self._curves]
        if not todo:
            self._ab_set_curves(paths)
            return
        self.ab_info.set_text(tr("ab_calc"))
        for pth in todo:
            fut = self.ex.submit(jobs.loudness_curves, pth)
            fut.add_done_callback(lambda f, pth=pth: GLib.idle_add(self._ab_curve_done, pth, paths, f,
                                                                    a_lufs, b_lufs))

    def _ab_curve_done(self, pth, paths, fut, a_lufs, b_lufs):
        try:
            self._curves[pth] = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"A/B: pomiar głośności {os.path.basename(pth)}: {e}", "error", tag="ab")
            return False
        if all(p in self._curves for p in paths) and self.ab.paths == paths:
            self.ab_info.set_text(tr("ab_files", a=a_lufs, b=b_lufs, d=abs(a_lufs - b_lufs)))
            self._ab_set_curves(paths)
        return False

    def _ab_set_curves(self, paths):
        self._ab_cur = (self._curves[paths[0]], self._curves[paths[1]], *self._ab_gains)
        ca, cb, ga, gb = self._ab_cur
        self.ab_vals["ai"].set_label(self._fmt_lufs(ca["integrated"] + ga))
        self.ab_vals["bi"].set_label(self._fmt_lufs(cb["integrated"] + gb))
        if "avg_spectrum" in ca and "avg_spectrum" in cb:      # co mastering zmienił w barwie (średnio)
            d = {k: AN.range_levels(cb["avg_spectrum"])[k] - AN.range_levels(ca["avg_spectrum"])[k]
                 for k in ("low", "mid", "high")}
            self.ab_spec_diff.set_text(tr("spec_diff", low=d["low"], mid=d["mid"], high=d["high"]))
        self._ab_tick()

    @staticmethod
    def _fmt_lufs(v):
        return "−∞" if v < -69 else f"{num(v)} LUFS"

    @staticmethod
    def _at(curve, pos, window):
        arr = curve
        i = int(round((pos - window) / 0.1))
        i = max(0, min(len(arr) - 1, i))
        return float(arr[i]) if len(arr) else -70.0

    def _ab_peak(self, db):
        if self._ab_cur is None:            # dopóki krzywe się liczą, miernik słyszanej wersji pokazuje szczyty
            self.ab_meters[self.ab.side].set_level(db)

    def _ab_sync(self):
        p = self.ab.playing
        self.ab_play.set_icon_name("media-playback-pause-symbolic" if p else "media-playback-start-symbolic")
        self.ab_play.set_tooltip_text(tr("pause") if p else tr("play"))

    def _ab_tick(self):
        self._st_n = (getattr(self, "_st_n", 0) + 1) % 5
        if not self._st_n:
            self._steps_refresh()
        if self.ab.pipe:
            self.ab.check_stall()
            pend = self.ab.pending_position()
            d, p = self.ab.duration(), (pend if pend is not None else self.ab.position())
            self.ab_pos.handler_block(self._ab_pos_h)
            self.ab_pos.set_range(0, max(d, 0.1))
            self.ab_pos.set_value(p)
            self.ab_pos.handler_unblock(self._ab_pos_h)
            self.ab_time.set_text(f"{C.fmt_dur(p)} / {C.fmt_dur(d)}")
            if self._ab_cur is not None:
                ca, cb, ga, gb = self._ab_cur
                vals = {}
                for side, c, g in (("a", ca, ga), ("b", cb, gb)):
                    vals[side] = (self._at(c["momentary"], p, 0.4) + g, self._at(c["short"], p, 3.0) + g)
                    self.ab_vals[side + "m"].set_label(self._fmt_lufs(vals[side][0]))
                    self.ab_vals[side + "s"].set_label(self._fmt_lufs(vals[side][1]))
                heard = self.ab.side
                for side in ("a", "b"):
                    for key in ("_h", "m", "s", "i"):
                        w = self.ab_vals[side + key]
                        (w.add_css_class if side == heard else w.remove_css_class)("ab-heard")
                spec = []
                for side, c, g in (("a", ca, ga), ("b", cb, gb)):
                    bands = c.get("bands")
                    if bands is not None and len(bands):
                        i = max(0, min(len(bands) - 1, int(round((p - 0.2) / 0.1))))
                        spec.append(dict(values=(bands[i].astype("float32") + g).tolist(), role=side,
                                         heard=side == heard, label=tr("ab_" + side)))
                if spec and (self.ab.playing or not self.ab_spec.curves):
                    self.ab_spec.set_curves(spec, "abs")
                for side in ("a", "b"):
                    if self.ab.playing:                           # każdy miernik = głośność chwilowa swojej wersji
                        self.ab_meters[side].set_level(vals[side][0])
                    (self.ab_meter_boxes[side].remove_css_class if side == heard
                     else self.ab_meter_boxes[side].add_css_class)("ab-quiet")
        return True

    # ================================================================ próbka i aktualność odsłuchu
    def _ab_set_stale(self, stale):
        self._ab_stale = stale
        self.ab_card.set_visible(not stale)
        self.ab_track_row.set_visible(not stale and self._ab_key == self.results_key)
        self.ab_stale_lbl.set_visible(stale)

    def _ab_check_stale(self):
        """Zmiana masteringu, poziomu, sposobu albo listy utworów -> stary odsłuch nie pasuje: stop i podpowiedź.
        Powrót do ustawień ostatniej normalizacji -> jej odsłuch wraca."""
        if not hasattr(self, "ab_card") or not self.ab_group.get_visible():
            return
        cur = self._key()
        if not self._ab_stale and self._ab_key is not None and self._ab_key != cur:
            self.ab.stop()
            self._ab_sync()
            self._ab_set_stale(True)
            self._pv_auto()
        elif self._ab_stale and self.results and self.results_key == cur:
            self._ab_fill()

    def _track_clicked(self, row):
        """1.0: klik w utwór na liście -> ten utwór w odsłuchu A/B (po eksporcie: jego wynik, inaczej próbka)."""
        t = next((t for t in self.tracks if t.row is row), None)
        if t is None or not t.info or t.info.error or self.busy:
            return
        res = getattr(self, "_ab_res", None) or []
        if res and not self._ab_stale and self.results_key == self._key():
            for i, r in enumerate(res):
                if r["info"].path == t.info.path:
                    self.ab_track_row.set_selected(i)
                    return
        pv = self._pv_tracks()
        if t in pv:
            self.ab.stop()
            self._ab_sync()
            if self.pv_track_row.get_selected() == pv.index(t):
                self._pv_auto_last = None
                self._pv_auto()
            else:
                self.pv_track_row.set_selected(pv.index(t))

    def _pv_tracks(self):
        return [t for t in self.tracks if t.info and not t.info.error]

    def _pv_refresh(self):
        names = [f"{n:02d} · {os.path.basename(t.path)}" for n, t in enumerate(self._pv_tracks(), 1)]
        sel = self.pv_track_row.get_selected()
        self.pv_track_row.set_model(Gtk.StringList.new(names))
        if names:
            self.pv_track_row.set_selected(min(sel, len(names) - 1) if sel != Gtk.INVALID_LIST_POSITION else 0)
        self.pv_btn.set_sensitive(bool(names) and not self.busy)
        self._pv_auto()
        self._auto_refresh()

    def _pv_auto(self):
        """Odsłuch A/B na dole zawsze gotowy: po wczytaniu utworu, zmianie utworu w „Próbce” albo ustawień
        próbka liczy się sama (bez odtwarzania). Wyniki eksportu mają pierwszeństwo – wtedy nic nie liczymy."""
        if getattr(self, "_pv_auto_id", None):
            GLib.source_remove(self._pv_auto_id)
        self._pv_auto_id = GLib.timeout_add(600, self._pv_auto_run)

    def _pv_auto_run(self):
        self._pv_auto_id = None
        if self.busy or not self._pv_tracks() or not hasattr(self, "ab_group"):
            return False
        if self.results and self.results_key == self._key():          # odsłuch po eksporcie już jest
            return False
        want = (self.pv_track_row.get_selected(), self._key())
        if self.ab_group.get_visible() and not getattr(self, "_ab_stale", False) and \
                getattr(self, "_pv_auto_last", None) == want:
            return False
        if getattr(self.ab, "playing", False) and getattr(self, "_pv_auto_last", None) and \
                self._pv_auto_last[1] == want[1]:
            return False                        # ta sama konfiguracja – nie przerywaj słuchania
        self.ab.stop()                          # 1.0: inny utwór / inny mastering -> odsłuch liczy się od nowa
        self.preview(auto=True)
        return False

    def preview(self, auto=False):
        tracks = self._pv_tracks()
        i = self.pv_track_row.get_selected()
        if not tracks or i >= len(tracks) or self.busy:
            return
        t = tracks[i]
        infos = self._infos()
        pl = N.plan(infos, self._target(), self._mode(), self._manual())
        kind, val = pl[t.info.path]                  # klucz = to, co idzie do normalizacji (kopia Doctora też)
        gain = val if kind == "gain" else val - (t.info.loud if kind == "loud" else t.info.lufs)
        ceil = N.ceiling(self._target(), self._manual())
        mkey, key = self._master(), self._key()
        if mkey == "smart":
            sp = self._smart_plan()
            if not sp:
                if not auto:
                    self.win.toast(tr("sa_wait"))
                return
            mkey = sp[0][t.info.path][0]
        self.ab.stop()
        self.pv_btn.set_sensitive(False)
        self.pv_spin.set_visible(True)
        self.pv_spin.set_spinning(True)
        self.pv_row.set_subtitle(tr("pv_busy"))
        fut = self.ex.submit(jobs.preview_excerpt, t.info.path, mkey, gain, ceil)
        self._pv_auto_last = (i, key)
        self._pv_full_tok = getattr(self, "_pv_full_tok", 0) + 1
        self._pv_full_args = (self._pv_full_tok, t, t.info.path, mkey, gain, ceil, key)
        fut.add_done_callback(lambda f: GLib.idle_add(self._preview_done, t, mkey, key, f, auto))

    def _preview_done(self, t, mkey, key, fut, auto=False):
        self.pv_spin.set_spinning(False)
        self.pv_spin.set_visible(False)
        self.pv_btn.set_sensitive(True)
        self.pv_row.set_subtitle("")
        try:
            r = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"próbka: {e}", "error", tag="preview")
            self.win.toast(str(e))
            return False
        target = self.target_row.get_model().get_string(self.target_row.get_selected())
        self.ab_group.set_visible(True)
        self.ab_group.set_description(tr("pv_desc", name=os.path.basename(t.path), preset=tr("mp_" + (mkey if isinstance(mkey, str) else "smart")),
                                         target=target))
        self._ab_key = key
        self._ab_open_base(r["a"], r["b"], r["a_lufs"], r["b_lufs"])
        self.ab_track_row.set_visible(False)
        if getattr(self, "_ab_stale", False):
            self._ab_set_stale(False)
            self.ab_track_row.set_visible(False)
        if not auto:
            self.ab.play()
        self._pv_full_start()
        return False

    # 0.29: the bottom A/B plays the WHOLE song – the 20-s excerpt is ready at once, the full song is mastered
    # in the background (same chain, same gain and ceiling) and replaces it when ready (cached per settings).
    def _pv_full_start(self):
        a = getattr(self, "_pv_full_args", None)
        if not a:
            return
        tok, t, path, mkey, gain, ceil, key = a
        self.ab_group.set_description(self.ab_group.get_description().split(" · ⏳")[0] + " · ⏳ " + tr("pv_full_busy"))
        fut = self.ex.submit(jobs.preview_excerpt, path, mkey, gain, ceil, 0.0)
        fut.add_done_callback(lambda f: GLib.idle_add(self._pv_full_done, tok, t, mkey, key, f))

    def _pv_full_done(self, tok, t, mkey, key, fut):
        if tok != getattr(self, "_pv_full_tok", 0) or t not in self.tracks or self._ab_key != key \
                or getattr(self, "_ab_stale", False) or (self.results and self.results_key == self._key()):
            return False                                        # settings / song changed meanwhile – stale result
        try:
            r = fut.result()
        except Exception as e:  # noqa: BLE001
            L.log(f"pełny odsłuch: {e}", "error", tag="preview")
            return False
        if getattr(self.ab, "playing", False):                  # do not cut what is being heard – swap after
            GLib.timeout_add(1000, lambda: self._pv_full_done(tok, t, mkey, key, fut) and False)
            return False
        target = self.target_row.get_model().get_string(self.target_row.get_selected())
        self.ab_group.set_description(tr("pv_desc_full", name=os.path.basename(t.path),
                                         preset=tr("mp_" + (mkey if isinstance(mkey, str) else "smart")), target=target))
        self._ab_open_base(r["a"], r["b"], r["a_lufs"], r["b_lufs"])
        self.ab_track_row.set_visible(False)
        return False

    def show_report(self, text):
        w = Adw.Window(transient_for=self.win, modal=True, title=tr("show_report"), default_width=860,
                       default_height=520)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        view = Gtk.TextView(editable=False, monospace=True, left_margin=16, top_margin=12, right_margin=16)
        view.get_buffer().set_text(text)
        tv.set_content(Gtk.ScrolledWindow(child=view))
        w.set_content(tv)
        w.present()

    # ================================================================ projekt
    def get_state(self):
        return dict(tracks=[t.path for t in self.tracks], master=self._master(), target=self._target(),
                    manual_lufs=self._manual(), mode=self._mode(),
                    wav_quality="cd" if self.wavq_row.get_selected() == 0 else "hires",
                    formats=[k for k, c in self.fmt.items() if c.get_active()],
                    artist=self.artist_row.get_text(), album=self.album_row.get_text(), cover=self.cover,
                    one_file=self.one_file_row.get_active(), gap=self.gap_row.get_value(),
                    xfade=self.xfade_row.get_value(), reference=self.ref_path, codec=self._ab_codec(),
                    doctor={t.path: t.recipe for t in self.tracks if t.fixed and t.recipe},
                    sources={t.path: t.source for t in self.tracks if t.source})

    def set_state(self, d, missing):
        if self.busy:
            return
        self.clear()
        sel = lambda row, order, key: key in order and row.set_selected(order.index(key))  # noqa: E731
        sel(self.master_row, M.ORDER, d.get("master"))
        if d.get("manual_lufs") is not None:
            self.manual_row.set_value(float(d["manual_lufs"]))
        sel(self.target_row, N.TARGET_ORDER, d.get("target"))
        sel(self.mode_row, N.MODES, d.get("mode"))
        self.wavq_row.set_selected(1 if d.get("wav_quality") == "hires" else 0)
        fm = d.get("formats") or ["wav"]
        for k, c in self.fmt.items():
            c.set_active(k in fm)
        self.artist_row.set_text(d.get("artist") or "")
        self.album_row.set_text(d.get("album") or "")
        cov = d.get("cover")
        self.set_cover(cov if cov and os.path.exists(cov) else None)
        if cov and not os.path.exists(cov):
            missing.append(cov)
        self.one_file_row.set_active(bool(d.get("one_file")))
        self.gap_row.set_value(float(d.get("gap", 2.0)))
        self.xfade_row.set_value(float(d.get("xfade", 0.0)))
        codec = d.get("codec")
        self.codec_dd.set_selected(AN.CODEC_ORDER.index(codec) + 1 if codec in AN.CODEC_ORDER else 0)
        paths = [p for p in d.get("tracks", []) if os.path.exists(p)]
        missing += [p for p in d.get("tracks", []) if not os.path.exists(p)]
        self._doctor_pending = {p: r for p, r in (d.get("doctor") or {}).items() if p in paths}
        if paths:
            self.add_files(paths)
            src = d.get("sources") or {}
            for t in self.tracks:
                if isinstance(src.get(t.path), dict):
                    t.source = dict(src[t.path])
        ref = d.get("reference")
        if ref and os.path.exists(ref):
            self.set_reference(ref)
        elif ref:
            missing.append(ref)
        else:
            self.set_reference(None)
