"""Zakładka WOKAL: 1–20 ścieżek, 10 opcji masteringu + MANUAL (kafle z suwakami), suwaki głośności i pogłosu/echa
działające na żywo, przycisk SCAL WSZYSTKIE ŚCIEŻKI W JEDNĄ."""
import os
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from ..engine import cleanup as CL  # noqa: E402
from ..engine import roles_store as RS  # noqa: E402
from ..engine import scratch as SC  # noqa: E402
from ..engine import vocal as V  # noqa: E402
from ..engine import vfx as VFX  # noqa: E402
from ..i18n import count, num, plural, tr  # noqa: E402
from . import common as C  # noqa: E402
from .. import i18n  # noqa: E402
from .. import log as L  # noqa: E402
from .mixer import LiveMixer  # noqa: E402
from .timeline import Lane, Timeline  # noqa: E402

MAX_TRACKS = 20
LETTERS = "ABCDEFGHIJKLMNOPQRST"


ROLE_UI = ("AUTO",) + RS.ROLE_NAMES           # 1.1.0: AUTO = no user role (never stored)
ROLE_RGB = dict(AUTO=(0.30, 0.76, 0.42), LEAD_PRIMARY=(0.96, 0.78, 0.14), LEAD_SECONDARY=(0.97, 0.56, 0.18),
                DOUBLE=(0.36, 0.60, 0.96), ADLIB=(0.68, 0.46, 0.96), BACKING=(0.18, 0.74, 0.76),
                CHORUS=(0.94, 0.40, 0.66), UNCERTAIN=(0.62, 0.62, 0.68))
ROLE_WARN_RGB = (0.92, 0.30, 0.24)               # changed / unverified – needs your confirmation
_ROLE_CSS = []


def _role_css():
    """Role colours on the card list (left stripe + tint) and dots in the role list."""
    if _ROLE_CSS:
        return
    rules = []
    for k, (r, g, b) in ROLE_RGB.items():
        c = f"rgb({int(r * 255)},{int(g * 255)},{int(b * 255)})"
        rules.append(f"dropdown.role-{k.lower()} > button {{ box-shadow: inset 4px 0 0 {c}; "
                     f"background-color: alpha({c}, 0.16); }}")
        rules.append(f"label.role-dot-{k.lower()} {{ color: {c}; }}")
    css = Gtk.CssProvider()
    css.load_from_data("\n".join(rules).encode(), -1)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 11)
    _ROLE_CSS.append(css)


def _role_dd_class(dd, key):
    for k in ROLE_UI:
        dd.remove_css_class("role-" + k.lower())
    dd.add_css_class("role-" + key.lower())


class VTrack:
    def __init__(self, path, preset):
        self.path = path
        self.preset = preset
        self.volume_db = 0.0
        self.fx = V.get_preset(preset).fx_default
        self.mute = False
        self.solo = False
        self.offset_ms = 0.0
        self.ops = []                       # edycje z osi czasu (wyciszenia, wklejenia) – czas ścieżki, bez offsetu
        self.repaired = None                # Smart Repair: naprawiona kopia w cache (oryginał nietknięty)
        self.smart_off = False              # raport SMART → Odrzuć: sam preset, bez korekt Smart Vocal
        self.manual = None                  # własne ustawienia „Ręczny” tej ścieżki (None = wspólne z zakładki)
        self.clips = []                     # osobne klipy (wklejki) na torze tej ścieżki
        self.track_id = RS.new_id()         # 1.1.0: stała tożsamość ścieżki (nie pozycja, nie nazwa)
        self.role = None                    # 1.1.0: rola potwierdzona przez użytkownika (roles_store), None = brak
        self.smart_cut = 0.0                # 1.2.0: łączne automatyczne ściszenie przez SMART (limit 12 dB łącznie)
        self.dry = self.wet = None          # pliki dla miksera (już przesunięte o offset_ms)
        self.raw = None                     # (dry, wet) prosto z renderu – przed przesunięciem
        self.duration = 0.0
        self.token = 0
        self.shift_token = 0
        self.error = ""
        self.w = {}


class Clip(VTrack):
    """Osobny klip na torze ścieżki (wklejony fragment): własne przesunięcie i przycięcie, a głośność, pogłos,
    M i S – po torze (ścieżce-rodzicu). Dźwięk: przetworzony plik źródłowy, przycięty do fragmentu."""
    _INHERIT = ("volume_db", "fx", "mute", "solo")

    def __init__(self, parent, path, preset):
        object.__setattr__(self, "parent", parent)
        super().__init__(path, preset)

    def __getattribute__(self, name):
        if name in Clip._INHERIT:
            return getattr(object.__getattribute__(self, "parent"), name)
        return object.__getattribute__(self, name)

    def __setattr__(self, name, value):
        if name in Clip._INHERIT:
            return                                          # ustawienia toru – klip ich nie nadpisuje
        object.__setattr__(self, name, value)


class Backing:
    """Podkład (instrumental): tylko do odsłuchu albo także do scalonego pliku."""
    def __init__(self, path):
        self.path = path
        self.volume_db = 0.0
        self.mute = False
        self.solo = False
        self.in_mix = False
        self.fx = 0
        self.ops = []                       # edycje z osi czasu (wyciszenia) – czas podkładu, bez offsetu
        self.offset_ms = 0.0
        self.raw = None
        self.shift_token = 0
        self.dry = None
        self.wet = None
        self.duration = 0.0
        self.error = ""


_PRESET_CSS = []


def _preset_pop_css():
    """Mała, zwarta lista presetów przy torze (jak menu kontekstowe, nie jak karta)."""
    if _PRESET_CSS:
        return
    css = Gtk.CssProvider()
    css.load_from_data(b"""
    popover.pma-preset-pop > contents { padding: 4px; min-width: 150px; }
    popover.pma-preset-pop list { background: transparent; }
    popover.pma-preset-pop row { min-height: 0; padding: 3px 8px; border-radius: 6px; }
    popover.pma-preset-pop label { font-size: 9pt; font-weight: normal; letter-spacing: 0; }
    """, -1)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                              Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 10)
    _PRESET_CSS.append(css)


class VocalPage(Gtk.Box):
    def __init__(self, win, executor):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.ex = executor
        self.tracks = []
        self.backing = None
        self._offset_src = {}
        self.clipboard = None              # (ścieżka źródłowa, od, do) – sekundy czasu ścieżki
        self._preset_batch = None          # kafelek presetu: zmiany wszystkich ścieżek = jedno cofnięcie
        self._tile_chosen = False          # 0.29: a tile picked this session -> new files get it, else "raw"
        self._quiet = 0                    # >0: zmiana z osi czasu / cofania – suwak nie zapisuje jej drugi raz
        self._pend = {}                    # (rodzaj, id) -> (obiekt, wartość przed zmianą, timer)
        self._redo = []                    # entries that restore undone states (Ctrl+Shift+Z / Ctrl+Y)
        self._undo = []                    # (rodzaj, obiekt, poprzednia wartość) – Ctrl+Z cofa ostatnią zmianę
        self._role_dlg = None              # 1.1.0: open role question of SMART AUTO (paused run)
        self._auto_pending = None
        self._role_rows = []
        self.fs = None
        self.album_preset = "raw"
        self.busy = False
        self.peak_hold = (-90.0, 0.0)
        self.manual = {**V.MANUAL_DEFAULT, **i18n.load_settings().get("vocal_manual", {})}
        self._manual_src = 0
        self.manual_w = {}
        self.mixer = LiveMixer(on_state=self._sync_play, on_level=self._on_level)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vexpand=True)
        self.stack.add_named(C.empty_page(tr("v_drop_title"), tr("v_drop_sub"), self.choose_files), "empty")
        self.stack.add_named(self._main(), "main")
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar.add_css_class("tl-topbar")
        self.tl_bar.set_margin_start(18)
        self.tl_bar.set_margin_end(18)
        self.tl_bar.set_margin_top(4)
        self.tl_bar.set_margin_bottom(4)
        # w węższym oknie pasek przewija się w poziomie (a podpisy chowa breakpoint w window.py) –
        # wcześniej jego szerokość nie pozwalała oknu się zwęzić i treść wychodziła poza ekran
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC, vscrollbar_policy=Gtk.PolicyType.NEVER,
                                propagate_natural_height=True, child=self.tl_bar)
        bar.append(sc)
        bar.append(Gtk.Separator())
        self.tl_topbar = bar
        self.append(bar)
        self.append(self.stack)
        self.bottom, self.status, self.progress, self.merge_btn = C.bottom_bar(tr("merge"), self.start_merge)
        self.auto_cancel_btn = Gtk.Button(label=tr("cancel"), visible=False, valign=Gtk.Align.CENTER)
        self.auto_cancel_btn.connect("clicked", lambda *_: self.smart_auto_cancel())
        self.bottom.insert_child_after(self.auto_cancel_btn, self.bottom.get_first_child())
        self.merge_bk_btn = Gtk.Button(label=tr("merge_bk_btn").upper(), tooltip_text=tr("merge_with_bk"))
        self.merge_bk_btn.add_css_class("master-btn")
        self.merge_bk_btn.add_css_class("merge-bk-btn")
        self.merge_bk_btn.connect("clicked", lambda *_: self.start_merge(True))
        self.bottom.insert_child_after(self.merge_bk_btn, self.bottom.get_first_child())
        self.album_btn = Gtk.Button(tooltip_text=tr("ho_btn_tip"), valign=Gtk.Align.CENTER)
        hb_ = Gtk.Box(spacing=6)
        hb_.append(Gtk.Label(label=tr("ho_btn")))
        hb_.append(Gtk.Image(icon_name="go-next-symbolic"))
        self.album_btn.set_child(hb_)
        self.album_btn.add_css_class("pill")
        self.album_btn.connect("clicked", lambda *_: self.handoff_album())
        self.bottom.insert_child_after(self.album_btn, self.merge_bk_btn)
        self.merge_btn.set_label(tr("merge_vocals_btn").upper())
        self.merge_btn.set_tooltip_text(tr("merge_vocals"))
        self.player_bar = self._player_bar()
        self.append(Gtk.Separator())
        self.append(self.player_bar)
        self.append(self.bottom)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, v, *_: (self.add_files(C.collect_audio(v.get_files())[0]), True)[1])
        self.add_controller(drop)
        GLib.timeout_add(150, self._tick)
        self._tile_chosen = False          # the default tile is set while building – that is not the user's choice
        self._update()

    # ================================================================ UI
    def _main(self):
        # szersza strona niż standardowe 600 px Adwaity – kafle MANUAL mieszczą się po 3–4 w rzędzie
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=28)
        for m in ("top", "bottom", "start", "end"):
            getattr(col, f"set_margin_{m}")(28 if m in ("start", "end") else 24)
        page = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                  child=Adw.Clamp(maximum_size=3000, tightening_threshold=2600, child=col))
        C.wheel_scrolls_page(page)

        g = Adw.PreferencesGroup(title=tr("v_style"), description=tr("v_style_sub"))
        cards = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                            max_children_per_line=12, min_children_per_line=2, column_spacing=8, row_spacing=8)
        self.cards = {}
        first = None
        for key in V.TRACK_ORDER:                     # 0.29: "Bez presetu" first – new files start without preset
            b = Gtk.ToggleButton()
            b.add_css_class("preset-card")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            n = Gtk.Label(label=tr("vp_" + key), xalign=0)
            n.add_css_class("preset-name")
            d = Gtk.Label(label=tr(f"vp_{key}_d"), xalign=0, wrap=True, max_width_chars=16, lines=2, ellipsize=Pango.EllipsizeMode.END)
            d.add_css_class("preset-desc")
            box.append(n)
            box.append(d)
            b.set_child(box)
            b.set_tooltip_text(f"{tr('vp_' + key)} – {tr(f'vp_{key}_d')}")
            if first:
                b.set_group(first)
            else:
                first = b
            b.connect("toggled", self._on_card, key)
            self.cards[key] = b
            cards.append(b)
        self.cards["raw"].set_active(True)
        g.add(cards)
        col.append(g)
        col.append(self._timeline_group())

        tg = Adw.PreferencesGroup(title=tr("v_tracks"))
        hb = Gtk.Box(spacing=4)
        lv = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=tr("level_all_tip"))
        lvb = Gtk.Box(spacing=6)
        lvb.append(Gtk.Image(icon_name="object-flip-vertical-symbolic"))
        lvb.append(Gtk.Label(label=tr("level_all")))
        lv.set_child(lvb)
        lv.add_css_class("flat")
        lv.connect("clicked", lambda *_: self.level_all())
        hb.append(lv)
        for icon, tip, cb in (("list-add-symbolic", tr("add_files"), self.choose_files),
                              ("edit-clear-all-symbolic", tr("clear"), self.clear)):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
            b.add_css_class("flat")
            b.connect("clicked", lambda *_, cb=cb: cb())
            hb.append(b)
        tg.set_header_suffix(hb)
        self.list = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=3,
                                min_children_per_line=1, column_spacing=12, row_spacing=12)
        tg.add(self.list)
        col.append(self._backing_group())      # podkład nad wokalami – jeden, wokali zwykle kilka
        col.append(tg)
        col.append(self._manual_group())
        return page

    # ---------------------------------------------------------------- MANUAL: kafle z suwakami
    TILES = (("mt_tone", ("lowcut", "body", "mud", "presence", "air")),
             ("mt_dyn", ("comp_thr", "comp_ratio", "attack", "release")),
             ("mt_clean", ("deess", "saturation")),
             ("mt_space", ("reverb_size", "predelay", "echo_ms", "echo_fb")))

    def _manual_group(self):
        g = Adw.PreferencesGroup(title=tr("v_manual"), description=tr("v_manual_sub"), visible=False)
        self.manual_group = g
        reset = Gtk.Button(icon_name="edit-undo-symbolic", tooltip_text=tr("mk_reset"), valign=Gtk.Align.CENTER)
        reset.add_css_class("flat")
        reset.connect("clicked", lambda *_: self._manual_reset())
        g.set_header_suffix(reset)
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, max_children_per_line=4,
                           min_children_per_line=2, column_spacing=16, row_spacing=16)
        for title, keys in self.TILES:
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            tile.add_css_class("card")
            tile.add_css_class("manual-tile")
            h = Gtk.Label(label=tr(title), xalign=0)
            h.add_css_class("heading")
            tile.append(h)
            for k in keys:
                lo, hi, step = V.MANUAL_RANGES[k]
                row = Gtk.Box(spacing=8)
                name = Gtk.Label(label=tr("mk_" + k), xalign=0, hexpand=True)
                name.add_css_class("caption")
                val = Gtk.Label(xalign=1)
                val.add_css_class("caption")
                val.add_css_class("numeric")
                row.append(name)
                row.append(val)
                sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
                sc.set_draw_value(False)
                sc.set_value(self.manual[k])
                sc.connect("value-changed", self._on_manual, k)
                tile.append(row)
                tile.append(sc)
                self.manual_w[k] = (sc, val)
                self._manual_label(k)
            flow.append(tile)
        g.add(flow)
        return g

    def _manual_label(self, k):
        self.manual_w[k][1].set_text(self._fmt_manual(k, self.manual[k]))

    @staticmethod
    def _fmt_manual(k, v):
        if k == "lowcut":
            t = f"{v:.0f} Hz"
        elif k in ("body", "mud", "presence", "air"):
            t = f"{num(v, '+.1f')} dB"
        elif k == "comp_thr":
            t = f"{num(v, '.0f')} dB"
        elif k == "comp_ratio":
            t = f"{num(v, '.1f')}:1"
        elif k in ("attack", "release", "predelay"):
            t = f"{v:.0f} ms"
        elif k == "echo_ms":
            t = tr("off") if v < 20 else f"{v:.0f} ms"
        elif k == "reverb_size":
            t = tr("off") if v < 0.2 else f"{num(v, '.1f')} s"
        elif k == "echo_fb":
            t = f"{v * 100:.0f}%"
        else:                                   # deess, saturation
            t = tr("off") if v <= 0 else f"{v:.0f}%"
        return t

    def _on_manual(self, sc, k):
        lo, hi, step = V.MANUAL_RANGES[k]
        self.manual[k] = round(sc.get_value() / step) * step
        self._manual_label(k)
        if self._manual_src:
            GLib.source_remove(self._manual_src)
        self._manual_src = GLib.timeout_add(700, self._manual_apply)   # render dopiero po puszczeniu suwaka

    def _manual_reset(self):
        for k, v in V.MANUAL_DEFAULT.items():
            self.manual_w[k][0].set_value(v)

    def _manual_apply(self):
        self._manual_src = 0
        s = i18n.load_settings()
        s["vocal_manual"] = self.manual
        i18n.save_settings(s)
        for t in self._all():
            if t.preset == "manual" and not t.manual:
                self._render(t)
        return False

    def _manual_visible(self):
        if not hasattr(self, "manual_group"):          # wołane już przy budowie kart, zanim powstały kafle
            return
        self.manual_group.set_visible(self.album_preset == "manual" or any(t.preset == "manual" for t in self.tracks))

    # ---------------------------------------------------------------- oś czasu
    def _timeline_group(self):
        g = Adw.PreferencesGroup(title=tr("tl_title"), description=tr("tl_sub"), visible=False)
        self.tl_group = g
        snap = Gtk.CheckButton(label=tr("tl_snap"), active=True, valign=Gtk.Align.CENTER)
        snap.connect("toggled", lambda b: setattr(self.timeline, "snap", b.get_active()))
        g.set_header_suffix(snap)
        self.timeline = Timeline(on_offset=self._tl_offset, on_seek=lambda t: self.mixer.seek(t),
                                 on_action=self.tl_action, on_volume=self._tl_volume,
                                 on_mute=self._tl_mute, on_solo=self._tl_solo)
        self.timeline.on_commit = lambda kind, obj, old: self._push_undo((kind, obj, old))
        self.timeline.on_context = self._tl_context
        self.timeline.on_preset = self._tl_preset
        self.timeline.preset_label = lambda t: tr("vp_" + t.preset) if t.preset in V.TRACK_ORDER else ""
        self.timeline.on_role = self._tl_role
        self.timeline.connect("realize", lambda *_: self._keep_scroll())    # disables jump-to-focus once
        self.timeline.role_label = self._role_label
        self.timeline.on_heights = lambda: None
        self.timeline.on_trim = lambda t, a, b: t in self._all() and self._edit(t, ["trim", a, b])
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.add_css_class("card")
        # pasek narzędzi osi czasu jest przypięty na górze zakładki (zawsze widoczny), patrz __init__
        self.tl_bar = self._tl_toolbar()
        for m in ("bottom", "start", "end"):
            getattr(self.timeline, f"set_margin_{m}")(10)
        card.append(self.timeline)
        # suwak przewijania widoku – widoczny po przybliżeniu (Ctrl + kółko / lupa)
        self.tl_adj = Gtk.Adjustment(lower=0, upper=1, page_size=1, step_increment=1, page_increment=10)
        self._tl_adj_h = self.tl_adj.connect("value-changed", self._tl_scrolled)
        self.tl_scroll = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.tl_adj, visible=False)
        from .timeline import LABEL_W, OFF_W
        self.tl_scroll.set_margin_start(10 + LABEL_W)
        self.tl_scroll.set_margin_end(10 + OFF_W)
        self.tl_scroll.set_margin_bottom(8)
        card.append(self.tl_scroll)
        GLib.timeout_add(100, self._tl_sync_scroll)
        g.add(card)
        return g

    def _tl_sync_scroll(self):
        """Suwak = widok osi czasu (początek, długość); po przybliżeniu pokazuje, którą część ścieżki widać."""
        tl = self.timeline
        start, length = tl._win()
        total = tl._total()
        zoomed = tl.view[1] > 0 and length < total - 1e-3
        if zoomed and self.mixer.playing and not (start <= tl.position <= start + length):
            start = max(0.0, min(total - length, tl.position - length * 0.1))   # widok podąża za odtwarzaniem
            tl.view = (start, length)
            tl.queue_draw()
        self.tl_scroll.set_visible(zoomed)
        if zoomed:
            a = self.tl_adj
            if (abs(a.get_upper() - total) > 1e-3 or abs(a.get_page_size() - length) > 1e-3
                    or abs(a.get_value() - start) > 1e-3):
                a.handler_block(self._tl_adj_h)
                a.configure(start, 0, total, length / 20, length * 0.9, length)
                a.handler_unblock(self._tl_adj_h)
        return True

    def _tl_scrolled(self, adj):
        tl = self.timeline
        if tl.view[1] > 0:
            tl.view = (adj.get_value(), tl.view[1])
            tl.queue_draw()

    def _tl_context(self, obj, x, y):
        """Menu pod prawym przyciskiem na osi czasu."""
        ag = Gio.SimpleActionGroup()

        def add(name, cb, enabled=True):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_: cb())
            a.set_enabled(enabled)
            ag.add_action(a)
        has_sel = bool(self.timeline.selection)
        add("cut", lambda: self.tl_action("cut"), has_sel)
        add("copy", lambda: self.tl_action("copy"), has_sel)
        add("paste", lambda: self.tl_action("paste"), bool(self.clipboard))
        add("silence", lambda: self.tl_action("silence"), has_sel)
        add("scratch", self.scratch_dialog)
        add("dj", self.dj_booth)
        add("intro", self.scratch_intro_dialog)
        add("delete", lambda: self.tl_action("delete") if self.timeline.selection else self._ctx_delete(obj),
            obj is not self.backing)
        add("delete_bk", lambda: self.set_backing(None), obj is self.backing)
        trk = obj.parent if isinstance(obj, Clip) else obj
        add("sclean", lambda: self.smart_clean("both", [trk]), trk in self.tracks)
        add("sreport", lambda: self.smart_report([trk]), trk in self.tracks)
        for name, cb in (("vfx", lambda k: self.fx_dialog(k)),
                         ("vfxedit", lambda i: self.fx_dialog(edit=(obj, i)))):
            pa = Gio.SimpleAction.new(name, GLib.VariantType.new("s"))
            pa.connect("activate", lambda _a, v, cb=cb: cb(v.get_string()))
            ag.add_action(pa)
        menu = Gio.Menu()
        edit = Gio.Menu()
        for key, act in (("tl_cut", "cut"), ("tl_copy", "copy"), ("tl_paste", "paste"), ("tl_silence", "silence")):
            edit.append(tr(key), "tl." + act)
        menu.append_section(None, edit)
        sc = Gio.Menu()
        sc.append(tr("dj_title") + "…", "tl.dj")
        sc.append(tr("si_title") + "…", "tl.intro")
        sc.append(tr("dj_presets") + "…", "tl.scratch")
        menu.append_section(None, sc)
        if obj in self.tracks or isinstance(obj, Clip):
            from .vfx_dialog import label as fx_label
            fxm = Gio.Menu()
            for k in VFX.ORDER:                                   # 1.2.0: on the selection (or this vocal)
                it = Gio.MenuItem.new(tr("vfx_" + k) + "…", None)
                it.set_action_and_target_value("tl.vfx", GLib.Variant("s", k))
                fxm.append_item(it)
            vf = Gio.Menu()
            vf.append_submenu(tr("vfx_menu"), fxm)
            mine = self.fx_list(obj)
            if mine:
                em = Gio.Menu()
                for op in mine:
                    it = Gio.MenuItem.new(fx_label(op) + "…", None)
                    it.set_action_and_target_value("tl.vfxedit", GLib.Variant("s", op[5]))
                    em.append_item(it)
                vf.append_submenu(tr("vfx_this", n=len(mine)), em)
            menu.append_section(None, vf)
            sm = Gio.Menu()
            sm.append(tr("sc_ctx"), "tl.sclean")
            sm.append(tr("rp_ctx_menu") + "…", "tl.sreport")
            menu.append_section(None, sm)
        rm = Gio.Menu()
        if obj is self.backing:
            rm.append(tr("ctx_delete_bk"), "tl.delete_bk")
        else:
            rm.append(tr("ctx_delete_clip") if isinstance(obj, Clip) else tr("ctx_delete_track"), "tl.delete")
        menu.append_section(None, rm)
        pop = Gtk.PopoverMenu.new_from_model(menu)
        pop.insert_action_group("tl", ag)
        pop.set_parent(self.timeline)
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(x), int(y), 1, 1
        pop.set_pointing_to(r)
        pop.set_has_arrow(False)
        pop.connect("closed", lambda p: GLib.idle_add(p.unparent))
        pop.popup()

    def _ctx_delete(self, obj):
        if isinstance(obj, Clip):
            if obj in obj.parent.clips:
                obj.parent.clips.remove(obj)
                self._push_undo(("clip_del", (obj,), None))
                self._clips_changed()
                self.win.toast(tr("tl_clip_deleted"))
        elif obj in self.tracks:
            self.remove(obj)
            self.win.toast(tr("ctx_track_deleted", name=os.path.basename(obj.path)))

    def _tl_toolbar(self):
        self.tl_labels = []                                # podpisy przycisków – chowane w wąskim oknie
        bar = Gtk.Box(spacing=6)
        for m in ("top", "start", "end"):
            getattr(bar, f"set_margin_{m}")(10)
        bar.set_margin_bottom(4)

        def btn(icon, tip, cb, label=None):
            b = Gtk.Button(tooltip_text=tip)
            if label:
                box = Gtk.Box(spacing=6)
                box.append(Gtk.Image(icon_name=icon))
                lb = Gtk.Label(label=label)
                self.tl_labels.append(lb)
                box.append(lb)
                b.set_child(box)
            else:
                b.set_icon_name(icon)
            b.add_css_class("flat")
            b.connect("clicked", lambda *_: cb())
            return b
        # narzędzie: Przesuń / Zaznacz – zawsze widoczne (też w menu Edycja, stan wspólny przez win.tool)
        tools = Gtk.Box()
        tools.add_css_class("linked")
        self.tool_btns = {}
        mv = Gtk.ToggleButton(icon_name="pma-pan-symbolic", tooltip_text=tr("tl_move_tip"), active=True)
        sel = Gtk.ToggleButton(icon_name="edit-select-symbolic", tooltip_text=tr("tl_select_tip"), group=mv)
        for name, b in (("move", mv), ("select", sel)):
            b.connect("toggled", lambda b, name=name: b.get_active() and self.set_tool(name))
            self.tool_btns[name] = b
            tools.append(b)
        bar.append(tools)
        bar.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
        # rozmiar torów – jedna ikona, po kliknięciu rozwija się Mała / Średnia / Duża / Wielka
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("top", "bottom", "start", "end"):
            getattr(pop_box, f"set_margin_{m}")(6)
        size_lb = Gtk.Label(label=tr("tl_h_m"))
        self._h_btns = {}
        first = None
        for h, key in ((40, "tl_h_s"), (80, "tl_h_m"), (130, "tl_h_l"), (200, "tl_h_xl")):
            b = Gtk.ToggleButton(label=tr(key), active=(h == 80))
            b.add_css_class("flat")
            b.get_child().set_xalign(0)
            if first:
                b.set_group(first)
            else:
                first = b

            def on_size(btn, h=h, key=key):
                if btn.get_active():
                    size_lb.set_label(tr(key))
                    if self.timeline.base_h != h:
                        self.timeline.set_heights(base=h, custom={})
            b.connect("toggled", on_size)
            self._h_btns[h] = b
            pop_box.append(b)
        pop_box.append(Gtk.Separator())
        self.tl_focus = Gtk.CheckButton(label=tr("tl_focus"), tooltip_text=tr("tl_focus_tip"))
        self.tl_focus.connect("toggled", lambda b: self.timeline.set_heights(focus=b.get_active()))
        pop_box.append(self.tl_focus)
        hb = Gtk.Box(spacing=6)
        hb.append(Gtk.Image(icon_name="view-list-symbolic"))
        hb.append(size_lb)
        self.tl_labels.append(size_lb)
        hsb = Gtk.MenuButton(child=hb, popover=Gtk.Popover(child=pop_box), tooltip_text=tr("tl_h_tip"))
        hsb.add_css_class("flat")
        bar.append(hsb)
        # 0.29 SMART AUTO: tryb pracy (domyślnie MANUAL – nic się nie zmienia) + przycisk uruchomienia
        # osobny, wąski wiersz pod paskiem: pasek narzędzi nie robi się szerszy (okno 420 px)
        arow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.END, margin_end=10, margin_bottom=4,
                           max_children_per_line=3, column_spacing=8, row_spacing=4)   # wraps in a 420-px window
        self.auto_status = Gtk.Label(xalign=1, ellipsize=3, hexpand=True, css_classes=["dim-label", "caption"])
        arow.append(self.auto_status)
        modes = Gtk.Box()
        modes.add_css_class("linked")
        self.auto_mode = "manual"
        self.auto_btns = {}
        first = None
        for key, lab, tip in (("manual", "auto_mode_manual", "auto_mode_manual_tip"),
                              ("auto", "auto_mode_auto", "auto_mode_auto_tip"),
                              ("assisted", "auto_mode_assisted", "auto_mode_assisted_tip")):
            b = Gtk.ToggleButton(label=tr(lab), tooltip_text=tr(tip), active=(key == "manual"), group=first)
            first = first or b
            b.connect("toggled", lambda b, key=key: b.get_active() and self.set_auto_mode(key))
            self.auto_btns[key] = b
            modes.append(b)
        arow.append(modes)
        rb = Gtk.Box(spacing=6)
        rb.append(Gtk.Image(icon_name="media-playback-start-symbolic"))
        rb.append(Gtk.Label(label=tr("auto_run_short")))
        self.auto_run_btn = Gtk.Button(child=rb, tooltip_text=tr("auto_run") + " – " + tr("auto_run_tip"), visible=False)
        self.auto_run_btn.add_css_class("suggested-action")
        self.auto_run_btn.connect("clicked", lambda *_: self.smart_auto())
        arow.append(self.auto_run_btn)
        self.auto_row = arow
        sp = Gtk.Box(hexpand=True)
        bar.append(sp)
        for icon, tip, f in (("zoom-out-symbolic", tr("tl_zoom_out"), 1.25), ("zoom-in-symbolic", tr("tl_zoom_in"), 0.8),
                             ("zoom-fit-best-symbolic", tr("tl_zoom_fit"), 0)):
            bar.append(btn(icon, tip, lambda f=f: self._tl_zoom(f)))
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(bar)
        outer.append(self.auto_row)
        return outer

    def set_tool(self, name):
        """Jedno miejsce zmiany narzędzia – przyciski na pasku i menu Edycja zawsze zgodne."""
        if self.timeline.tool != name:
            self.timeline.set_tool(name)
        b = self.tool_btns.get(name)
        if b and not b.get_active():
            b.set_active(True)
        act = self.win.lookup_action("tool") if hasattr(self.win, "lookup_action") else None
        if act and act.get_state().get_string() != name:
            act.set_state(GLib.Variant("s", name))

    def _icon_label(self, icon, text):
        box = Gtk.Box(spacing=6)
        box.append(Gtk.Image(icon_name=icon))
        lb = Gtk.Label(label=text)
        self.tl_labels.append(lb)
        box.append(lb)
        return box

    def _tl_zoom(self, f):
        tl = self.timeline
        if not f:
            tl.view = (0.0, 0.0)
        else:
            start, length = tl._win()
            total = tl._total()
            new = max(0.5, min(total, length * f))
            c = tl.position if start <= tl.position <= start + length else start + length / 2
            start = c - (c - start) * new / length
            tl.view = (0.0, 0.0) if new >= total - 1e-6 else (max(0.0, min(total - new, start)), new)
        tl.queue_draw()

    # ---------------------------------------------------------------- edycja: wytnij / kopiuj / wklej / wycisz
    def _sel_tracks(self):
        """Zaznaczone ścieżki: [(ścieżka, od, do)] w czasie ścieżki (bez offsetu) + (od, do) na osi czasu."""
        sel = self.timeline.selection
        if not sel:
            return [], None
        objs, a, b = sel
        out = []
        bk = self.backing
        if bk and bk in objs and bk.raw:
            off = bk.offset_ms / 1000
            out.append((bk, max(0.0, a - off), max(0.0, b - off)))
        for t in self.tracks:
            if t in objs:
                off = t.offset_ms / 1000
                out.append((t, max(0.0, a - off), max(0.0, b - off)))
                for c in t.clips:                     # klipy (wklejki) na tym torze, które zachodzą na zaznaczenie
                    cs, ce = self._clip_span(c)
                    if ce > a and cs < b:
                        coff = c.offset_ms / 1000
                        out.append((c, max(0.0, max(a, cs) - coff), max(0.0, min(b, ce) - coff)))
        return out, (a, b)

    @staticmethod
    def _clip_span(c):
        """Początek i koniec klipu na osi czasu (z przycięcia)."""
        s_, e_ = 0.0, c.duration or 1e9
        for op in c.ops:
            if op[0] == "trim":
                s_, e_ = max(s_, op[1]), min(e_, op[2])
        off = c.offset_ms / 1000
        return off + s_, off + e_

    def tl_action(self, act):
        if act == "play":
            self.mixer.toggle()
            return
        if self.busy:
            return
        if act in ("undo", "redo"):
            self._flush_pending()
            src, dst = (self._undo, self._redo) if act == "undo" else (self._redo, self._undo)
            while src:
                entry = src.pop()
                res = self._revert(entry)
                if res is None:
                    continue                                    # target no longer exists – skip it
                inverse, key = res
                dst.append(inverse)
                self.win.toast(tr(("tl_undone_" if act == "undo" else "tl_redone_") + key))
                self.timeline.queue_draw()
                self._auto_refresh()
                return
            self.win.toast(tr("tl_nothing_" + act))
            return
        if act == "delete" and not self.timeline.selection and isinstance(self.timeline.selected, Clip):
            c = self.timeline.selected                                   # Delete na klipie = usuń klip
            c.parent.clips.remove(c)
            self._push_undo(("clip_del", (c,), None))
            self.timeline.selected = c.parent
            self._clips_changed()
            self.win.toast(tr("tl_clip_deleted"))
            return
        if act == "delete" and not self.timeline.selection:
            self.win.toast(tr("tl_need_sel"))
            return
        if act in ("copy", "cut", "silence", "delete"):
            items, span = self._sel_tracks()
            if not items:
                self.win.toast(tr("tl_need_sel"))
                return
            if act in ("copy", "cut"):
                # schowek: fragment każdej ścieżki + jej przesunięcie względem początku zaznaczenia na osi czasu
                # razem z edycjami źródła: klip ma dokładnie to, co słychać w zaznaczeniu (wklejki, skrecze…)
                vocal = [it for it in items if it[0] is not self.backing]
                if not vocal and act == "copy":
                    self.win.toast(tr("bk_no_copy"))
                    return
                if vocal:
                    self.clipboard = [(t.path, a, b, (t.offset_ms / 1000 + a) - span[0], [list(o) for o in t.ops],
                                       t.preset) for t, a, b in vocal]
                L.log(f"skopiowano {span[1] - span[0]:.2f} s z {len(items)} {plural(len(items), 'stem', 'pl')}",
                      tag="edit")
            if act == "silence":
                self._edit_many([(t, ["silence", a, b]) for t, a, b in items])
            elif act in ("cut", "delete"):
                self._delete_range(items)
            d = span[1] - span[0]
            self.win.toast(tr("tl_" + act + "_done", d=d) + (f" · {len(items)}×" if len(items) > 1 else ""))
            return
        if act == "paste":
            if not self.clipboard:
                self.win.toast(tr("tl_empty_clip"))
                return
            tl = self.timeline
            items, span = self._sel_tracks()
            at = span[0] if span else tl.position                  # początek wklejania na osi czasu
            by_path = {t.path: t for t in self.tracks}
            single = len(self.clipboard) == 1
            sel_row = tl.selected.parent if isinstance(tl.selected, Clip) else tl.selected
            new = []
            for path, a, b, rel, src_ops, preset in self.clipboard:
                src = by_path.get(path)
                if src is None:
                    continue
                # jedna ścieżka: na tor zaznaczonej ścieżki; kilka: każda na swój tor, w tym samym ułożeniu.
                # Wklejka to OSOBNY klip – przesuwa się niezależnie od reszty toru.
                row = sel_row if single and sel_row in self.tracks else src
                c = Clip(row, path, preset)
                c.ops = [list(o) for o in src_ops if o[0] != "trim"] + [["trim", a, b]]
                c.offset_ms = round((at + rel - a) * 1000)
                row.clips.append(c)
                new.append(c)
            if not new:
                self.win.toast(tr("tl_src_missing"))
                return
            self._push_undo(("clip_add", tuple(new), None))
            self._clips_changed(render=new)
            tl.selected = new[0]
            d = max(it[2] - it[1] for it in self.clipboard)
            self.win.toast(tr("tl_paste_done", d=d, at=C.fmt_dur(at)) + (f" · {len(new)}×" if len(new) > 1 else ""))

    def play_toggle(self):
        """Play / pauza; zapamiętuje miejsce startu (Stop tam wraca, jak w Audacity)."""
        if not self.mixer.playing:
            self._play_from = self.mixer.position()
        self.mixer.toggle()

    def stop_play(self):
        self.mixer.pause()
        self.mixer.seek(getattr(self, "_play_from", 0.0), now=True)

    def to_end(self):
        d = self.mixer.duration()
        if d > 0:
            self.mixer.seek(max(0.0, d - 0.05), now=True)

    def to_start(self):
        """Powrót na początek ścieżki (przycisk ⏮ obok Play albo klawisz Home)."""
        self.mixer.seek(0, now=True)
        tl = self.timeline
        tl.position = 0.0
        if tl.view[1] > 0:
            tl.view = (0.0, tl.view[1])
        tl.queue_draw()

    # ---------------------------------------------------------------- skrecze
    def scratch_dialog(self):
        """Skrecze: źródło (zaznaczony wokal albo gotowy dźwięk), gatunek i wzorzec na siatce bitu.
        Tempo, faza uderzeń i „raz” wykrywane z podkładu; preset ląduje na najbliższym takcie."""
        items, span = self._sel_tracks()
        d = Adw.AlertDialog(heading=tr("sc_title"), body=tr("sc_body"))
        grp = Adw.PreferencesGroup()
        src_row = Adw.ComboRow(title=tr("sc_source"),
                               model=Gtk.StringList.new([tr("sc_src_sel")] + [tr("sc_src_" + k) for k in SC.SOURCES]))
        src_row.set_selected(0 if items else 1)
        src_row.set_subtitle(tr("sc_src_sub"))
        genres = list(SC.GENRES)
        genre_row = Adw.ComboRow(title=tr("sc_genre"), model=Gtk.StringList.new([tr("sc_g_" + g) for g in genres]))
        genre_row.set_selected(genres.index("rap"))
        pat_row = Adw.ComboRow(title=tr("sc_pattern"))
        bpm_row = Adw.SpinRow.new_with_range(60, 200, 0.5)
        bpm_row.set_title(tr("sc_bpm"))
        bpm_row.set_digits(1)
        bpm_row.set_value(float(getattr(self, "_bpm", None) or 90.0))
        bars_opts = [2, 4, 8, 16, 32]                      # w uderzeniach: ½ taktu, 1, 2, 4, 8 taktów
        bars = Adw.ComboRow(title=tr("sc_len"), model=Gtk.StringList.new([tr("sc_len_" + str(b)) for b in bars_opts]))
        bars.set_selected(1)
        if span:
            bars.set_subtitle(tr("sc_beats_sub", s=span[1] - span[0]))
        rng = Adw.ComboRow(title=tr("sc_range"), model=Gtk.StringList.new([tr("sc_range_start"), tr("sc_range_all")]))
        for r in (src_row, genre_row, pat_row, bpm_row, bars, rng):
            grp.add(r)

        def fill_patterns(*_):
            g = genres[genre_row.get_selected()]
            pat_row.set_model(Gtk.StringList.new([tr("sc_p_" + k) for k in SC.GENRES[g]]))
            pat_row.set_selected(0)
            detect()

        def sync_rows(*_):
            rng.set_visible(src_row.get_selected() == 0)
        src_row.connect("notify::selected", sync_rows)
        genre_row.connect("notify::selected", fill_patterns)
        d.set_extra_child(grp)
        d.add_response("cancel", tr("cancel"))
        d.add_response("ok", tr("sc_apply"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("ok")
        grid = {"g": None}

        def detect():
            b = self.backing
            if not (b and b.raw):
                bpm_row.set_subtitle(tr("sc_no_bk"))
                return
            g = genres[genre_row.get_selected()]
            bpm_row.set_subtitle(tr("sc_detecting"))
            fut = self.ex.submit(SC.detect_grid, b.raw, g)

            def got(f):
                try:
                    bpm, beat0, bar0 = f.result()
                    off = b.offset_ms / 1000                  # siatka w czasie osi (podkład może być przesunięty)
                    grid["g"] = (bpm, beat0 + off, bar0 + off)
                    self._bpm = bpm
                    bpm_row.set_value(bpm)
                    bpm_row.set_subtitle(tr("sc_detected_grid", bar=bar0 + off))
                except Exception:  # noqa: BLE001
                    bpm_row.set_subtitle(tr("sc_manual"))
                return False
            fut.add_done_callback(lambda f: GLib.idle_add(got, f))
        fill_patterns()
        sync_rows()

        def resp(_d, r):
            if r != "ok":
                return
            bpm = bpm_row.get_value()
            self._bpm = bpm
            key = SC.GENRES[genres[genre_row.get_selected()]][pat_row.get_selected()]
            n = bars_opts[bars.get_selected()]
            if src_row.get_selected() > 0:                       # gotowy dźwięk -> nowa ścieżka Sample na siatce
                kind = SC.SOURCES[src_row.get_selected() - 1]
                at = span[0] if span else self.mixer.position()
                g = grid["g"]
                if g and abs(g[0] - bpm) < 0.01:                 # na najbliższy „raz” (wzorce) / uderzenie (style)
                    at = SC.snap_to_grid(at, bpm, g[1], g[2], "bar" if key in SC.PATTERNS else "beat")
                fut = self.ex.submit(SC.render_preset, kind, key, bpm, n, self.fs or 48000)
                fut.add_done_callback(lambda f: GLib.idle_add(self._preset_ready, f, at, kind))
                return
            if not items:
                self.win.toast(tr("sc_need_sel"))
                return
            whole = "all" if rng.get_selected() == 1 else "start"
            self._edit_many([(t, ["scratch", a, bb, bpm, key, n, whole]) for t, a, bb in items])
            self.win.toast(tr("sc_done", n=n, bpm=bpm, style=tr("sc_p_" + key)))
        d.connect("response", resp)
        d.present(self.win)

    def _delete_range(self, items):
        """Usuń zaznaczenie: klipy w całości – usunięte, częściowo – przycięte (w środku – podział na dwa),
        sama ścieżka – cisza (czasu wokalu nie wycinamy, żeby nie rozjechał się z bitem). Jedno Ctrl+Z."""
        entries, edits, added, removed = [], [], [], []
        for t, a, b in items:
            if not isinstance(t, Clip):
                edits.append((t, ["silence", a, b]))
                continue
            s_, e_ = 0.0, t.duration or 1e9
            for op in t.ops:
                if op[0] == "trim":
                    s_, e_ = max(s_, op[1]), min(e_, op[2])
            if a <= s_ + 0.005 and b >= e_ - 0.005:
                removed.append(t)
            elif a <= s_ + 0.005:
                edits.append((t, ["trim", b, e_]))
            elif b >= e_ - 0.005:
                edits.append((t, ["trim", s_, a]))
            else:                                                 # środek klipu -> dwa klipy
                edits.append((t, ["trim", s_, a]))
                c2 = Clip(t.parent, t.path, t.preset)
                c2.offset_ms = t.offset_ms
                c2.ops = [list(o) for o in t.ops] + [["trim", b, e_]]
                t.parent.clips.append(c2)
                added.append(c2)
        for c in removed:
            c.parent.clips.remove(c)
        if edits:
            for t, op in edits:
                t.ops.append(op)
            entries.append(("ops", tuple(t for t, _ in edits), None))
        if removed:
            entries.append(("clip_del", tuple(removed), None))
        if added:
            entries.append(("clip_add", tuple(added), None))
        if entries:
            self._push_undo(("batch", tuple(entries), None))
        for t in dict.fromkeys(t for t, _ in edits):
            self._post(t)
        self.timeline.selection = None
        self._clips_changed(render=added)

    def _clips_changed(self, render=()):
        for c in render:
            self._render(c)
        self._tl_refresh()
        self._remix()

    def dj_booth(self):
        """Live DJ booth: two decks (beat / acapella), scratch with the mouse, record into a new track."""
        from .dj_page import DJWindow
        if getattr(self.mixer, "playing", False):
            self.mixer.pause()
        DJWindow(self).present()

    def doctor(self):
        """Mastering Doctor dla wokali: diagnoza nagrania; „Po” = wokal po obróbce Smart (sucha ścieżka)."""
        from .doctor_dialog import DoctorDialog
        tracks = [t for t in self.tracks if not t.error]
        if not tracks:
            self.win.toast(tr("dr_no_vocals"))
            return
        sel = self.timeline.selected
        sel = sel.parent if isinstance(sel, Clip) else sel
        start = tracks.index(sel) if sel in tracks else 0
        items = [dict(name=os.path.basename(t.path), path=t.path, after=self._heard_file(t)) for t in tracks]
        DoctorDialog(self.win, self.ex, items, "vocal", start).present()

    def _heard_file(self, t):
        """1.2.0: what is heard from a track without its offset: preset render + timeline edits + vocal effects
        (the edited file is already in the cache after _post; without edits = the preset render as before)."""
        if not t.raw:
            return None
        if not t.ops:
            return t.raw[0]
        try:
            sources = {o.path: o.raw for o in self.tracks if o.raw}
            return V.prepare_track(*t.raw, [list(op) for op in t.ops], sources, 0.0)["dry"]
        except Exception as e:  # noqa: BLE001
            L.log(f"{os.path.basename(t.path)}: doctor input: {e}", "warn", tag="ui")
            return t.raw[0]

    def batch_dialog(self, paths=None):
        """Plik / Efekty → Smart Batch: wiele wokali -> gotowe pliki + raport (oryginały nietknięte)."""
        from .batch_dialog import BatchDialog
        d = BatchDialog(self)
        if paths:
            d.add_paths(paths)
        self._batch = d
        d.present()

    def batch_accept(self, picks):
        """Smart Batch → Akceptuj. picks: [(źródło, wynik, z_projektu)]. Wokal z projektu zostaje podmieniony
        w miejscu (przesunięcie, głośność, M/S i edycje zostają – bez „clean”, bo jest już w pliku), plik z dysku
        – nowa ścieżka. Preset Sample: tylko poziom. Całość = jeden krok Ctrl+Z."""
        entries, new = [], []
        for src, out, from_track in picks:
            old = next((t for t in self.tracks if t.path == src), None) if from_track else None
            if old is None and len(self.tracks) >= MAX_TRACKS:
                continue
            if any(t.path == out for t in self.tracks):
                continue
            nt = VTrack(out, "sample")
            nt.fx = 0
            if old is not None and not old.clips:
                for k in ("volume_db", "mute", "offset_ms"):
                    setattr(nt, k, getattr(old, k))
                if old.role:                                    # processed file = other material: kept, to re-confirm
                    nt.role = dict(old.role, state=RS.CHANGED)
                nt.ops = [list(o) for o in old.ops if o[0] != "clean"]
                i = self.tracks.index(old)
                self.tracks[i] = nt
                entries += [("track_del", old, i), ("track_add", nt, None)]
            else:
                self.tracks.append(nt)
                entries.append(("track_add", nt, None))
            new.append(nt)
            L.log(f"Smart Batch: {os.path.basename(out)} -> projekt", tag="batch")
        if not new:
            return 0
        if self.fs is None:
            try:
                self.fs = sf.info(new[0].path).samplerate
            except Exception:  # noqa: BLE001
                self.fs = 48000
        self._push_undo(("batch", tuple(entries), None) if len(entries) > 1 else entries[0])
        self._rebuild()
        for t in new:
            self._render(t)
        self._remix()
        self._update()
        return len(new)

    # ================================================================ Smart Cleanup + Smart Repair (0.26)
    def _restore_repaired(self, t):
        fut = self.ex.submit(CL.repair_path, t.path)

        def done(f):
            try:
                t.repaired = f.result()[0]
            except Exception as e:  # noqa: BLE001
                L.log(f"{os.path.basename(t.path)}: repair: {e}", "error", tag="smart")
            if t in self.tracks:
                for o in [t] + t.clips:
                    self._render(o)
            return False
        fut.add_done_callback(lambda f: GLib.idle_add(done, f))

    def smart_clean(self, mode="both", tracks=None):
        """Efekty → Smart Cleanup / Repair: bez ustawień. mode: both | clean | repair. tracks=None -> wszystkie.
        Naprawa – kopia w cache; czyszczenie – jedna edycja „clean” na ścieżkę. Całość = jeden krok Ctrl+Z."""
        pool = self.tracks if tracks is None else tracks       # pusta lista = nic do zrobienia (nie „wszystkie”)
        tracks = [t for t in pool if t in self.tracks and not t.error]
        if not tracks:
            self.win.toast(tr("dr_no_vocals") if not self.tracks else tr("sc_nothing"))
            return
        if getattr(self, "_sc_running", False) or getattr(self, "_an_running", False):
            self._job_busy_toast()
            return
        self._sc_running = True
        self._job_start("rp_job_clean", len(tracks))
        from ..engine.assistant import status as _st
        self._sc_prev = {t: _st(self.win.asst_done, "clean", t.path) == "done" for t in tracks}
        self.win.toast(tr("sc_working"))
        res = {}

        def step_repair(t):
            if mode == "clean":
                return step_clean(t, None)
            fut = self.ex.submit(CL.repair_path, t.path)
            fut.add_done_callback(lambda f: GLib.idle_add(after_repair, t, f))

        def after_repair(t, f):
            try:
                out, rep = f.result()
            except Exception as e:  # noqa: BLE001
                res[t] = dict(error=str(e))
                return finish()
            res[t] = dict(repair=rep, new=out)
            step_clean(t, out)
            return False

        def step_clean(t, out):
            res.setdefault(t, {})
            if mode == "repair" or any(op[0] == "clean" for op in t.ops):
                res[t]["already"] = mode != "repair"
                return finish()
            fut = self.ex.submit(CL.cleanup_path, out or t.repaired or t.path)
            fut.add_done_callback(lambda f: GLib.idle_add(after_clean, t, f))

        def after_clean(t, f):
            try:
                res[t]["op"], res[t]["clean"] = f.result()
            except Exception as e:  # noqa: BLE001
                res[t]["error"] = str(e)
            finish()
            return False

        def finish():
            done_n = sum(1 for r in res.values() if "op" in r or "error" in r or r.get("already") or mode == "repair")
            j = getattr(self, "_job", None)
            if j and done_n > j["done"]:
                j["done"] = done_n
                self._job_show()
            if len(res) < len(tracks) or any("op" not in r and "error" not in r and not r.get("already")
                                             and mode != "repair" for r in res.values()):
                return False
            self._sc_running = False
            self._job_end()
            self._smart_clean_apply(tracks, res)
            return False
        for t in tracks:
            step_repair(t)

    def _smart_clean_apply(self, tracks, res, show=True, push=True):
        entries = []
        for t in tracks:
            r = res.get(t, {})
            if r.get("error") or t not in self.tracks:
                continue
            new = r.get("new")
            n0 = len(entries)
            if new and new != t.repaired:
                entries.append(("repair", t, t.repaired))
                t.repaired = new
                for o in [t] + t.clips:
                    self._render(o)
            if r.get("op"):
                t.ops.append(r["op"])
                entries.append(("ops", t, None))
                if not (new and t.raw is None):
                    self._post(t)
            # ponowne uruchomienie na niezmienionym materiale: raport nie udaje nowej obróbki
            r["unchanged"] = getattr(self, "_sc_prev", {}).get(t, False) and len(entries) == n0
        if entries and push:
            self._push_undo(("batch", tuple(entries), None) if len(entries) > 1 else entries[0])
        if entries:
            self.timeline.queue_draw()
        for t in tracks:                                     # asystent: ten materiał już sprawdzony
            r = res.get(t, {})
            if t in self.tracks and not r.get("error") and ("repair" in r or "op" in r or r.get("already")):
                prev = (self.win.asst_done.get("clean") or {}).get(t.path, {})
                warn = sum(x["n"] for x in r.get("repair") or [] if not x["fixed"]) if "repair" in r else prev.get("warn", 0)
                self.win.assistant_note("clean", t.path, warn=warn)
        if show:
            self._smart_clean_report(tracks, res, bool(entries))
        return entries

    def _smart_clean_report(self, tracks, res, changed):
        """SMART REPORT (wspólny standard): jeden raport na ścieżkę. Zachowaj = zostaw, Cofnij zmiany = Ctrl+Z."""
        from ..engine import report as RP
        from .smart_report import SmartReport
        reps = []
        for t in tracks:
            r = dict(res.get(t, {}))
            hist = tr("rp_hist_same") if r.get("unchanged") else None
            rp = RP.cleanup_repair(os.path.basename(t.path), r, tr, hist)
            rp["charts"] = dict(before=t.path, after=t.repaired if t.repaired and os.path.exists(t.repaired) else None)
            if r.get("unchanged") and rp["status"] in ("done", "nothing"):
                rp["status"] = "unchanged"
            reps.append(rp)
        from ..engine.report import cleanup_item
        new_copies = [res[t]["new"] for t in tracks if res.get(t, {}).get("new")]
        gone = [cleanup_item(p, "cache", tr("rp_cl_repair_copy", name=os.path.basename(p))) for p in dict.fromkeys(new_copies)]
        for rp in reps:
            rp["cleanup"] = dict(on_reject=gone) if changed and gone else None

        def undo(_i):
            from .smart_report import remove_items
            self.tl_action("undo")
            n, size, sk = remove_items(gone, self.win.protected_paths())   # po cofnięciu kopie nie są już używane
            if n:
                from ..engine.report import mb
                self.win.toast(tr("rp_cl_done", n=n, size=mb(size)))
        d = SmartReport(self.win, reps, on_accept=lambda _i: None, on_reject=undo if changed else None,
                        accept_label=tr("rp_keep"), reject_label=tr("rp_undo"))
        self._sc_dialog = d
        d.present()

    # ================================================================ SMART AUTO (0.29) – wokale
    def set_auto_mode(self, mode):
        """MANUAL = dotychczasowa praca (nic nie jest uruchamiane), SMART AUTO = przycisk „Uruchom SMART AUTO”."""
        self.auto_mode = mode
        if self.auto_btns[mode].get_active() is False:
            self.auto_btns[mode].set_active(True)
        self.auto_run_btn.set_visible(mode in ("auto", "assisted"))
        self.auto_run_btn.set_tooltip_text(tr("asp_run_tip") if mode == "assisted" else tr("auto_run") + " – " + tr("auto_run_tip"))
        self._auto_status(tr("auto_s_ready") if mode == "auto" else (tr("asp_s_ready") if mode == "assisted" else ""))
        self._auto_refresh()

    def _auto_applied(self, t):
        """Czy wynik zaakceptowanego SMART AUTO nadal jest na ścieżce (po Ctrl+Z – nie, po Redo – znów tak)."""
        sig = getattr(t, "auto_sig", None)
        if not sig:
            return False
        rep, op = sig
        return (rep is None or t.repaired == rep) and (op is None or any(o is op or list(o) == list(op) for o in t.ops))

    def _auto_refresh(self):
        """Stała informacja przy przycisku: dla ilu wokali SMART AUTO jest zastosowany."""
        if not hasattr(self, "auto_status") or getattr(self, "_job", None):
            return
        live = [t for t in self.tracks if not t.error]
        n = sum(1 for t in live if self._auto_applied(t))
        last = getattr(self, "_auto_last", None)
        checked = sum(1 for t in live if last and t in last["checked"])
        if not n and last and not last["changed"] and checked:          # przebieg bez potrzeby zmian
            n, txt = checked, tr("auto_s_done_nochange", c=checked, total=len(live))
        elif n:
            txt = tr("auto_s_applied", n=n, c=max(checked, n), total=len(live))
        if n:
            self.auto_status.set_text("✓ " + txt)
            self.auto_status.set_tooltip_text(tr("auto_s_applied_tip"))
            self.auto_status.remove_css_class("dim-label")
            self.auto_status.add_css_class("success")
        else:
            self.auto_status.remove_css_class("success")
            self.auto_status.add_css_class("dim-label")
            if self.auto_status.get_text().startswith("✓"):
                self.auto_status.set_text(tr("auto_s_ready") if self.auto_mode == "auto" else "")
        for t in live:
            lb = t.w.get("auto_lb") if hasattr(t, "w") else None
            if lb is not None:
                lb.set_visible(self._auto_applied(t))

    def _auto_status(self, text):
        """Stan SMART AUTO: mały napis obok przełącznika + dolny pasek (jak dotąd)."""
        self.auto_status.set_text(text)
        self.auto_status.set_tooltip_text(text or None)
        if text and not getattr(self, "_job", None):
            self.status.set_text(text)

    def smart_auto(self, tracks=None):
        """SMART AUTO dla wokali projektu: analiza -> plan -> istniejące Repair / Cleanup -> weryfikacja -> raport.
        Nic nie trafia do projektu przed „Akceptuj” (wtedy jeden krok Ctrl+Z). Pomijane: wyciszone ścieżki,
        Odrzuć Smart (smart_off), preset Sample, materiał, który nie jest wokalem. Eksport nigdy nie startuje."""
        from ..engine.intel.auto import vocal as AV
        tracks = [t for t in (self.tracks if tracks is None else tracks) if t in self.tracks and not t.error]
        if not tracks:
            self.win.toast(tr("dr_no_vocals"))
            return
        if getattr(self, "_job", None) or getattr(self, "_sc_running", False) or getattr(self, "_an_running", False):
            self._job_busy_toast()
            return
        gen = getattr(self, "_auto_gen", 0) + 1
        self._auto_gen = gen
        out, futs = {}, {}
        self._auto_futs = futs
        self._job_start("auto_job", len(tracks))
        self.auto_status.set_text(tr("auto_s_working"))
        self.auto_cancel_btn.set_visible(True)
        self.auto_run_btn.set_sensitive(False)
        for t in tracks:
            if t.mute:
                out[t] = dict(skip="auto_v_skip_muted", name=os.path.basename(t.path))
                self._job_step()
                continue
            already = any(o[0] == "clean" for o in t.ops)
            f = self.ex.submit(AV.run_track, t.path, t.preset, t.smart_off, already, t.offset_ms,
                               self.backing.path if getattr(self, "backing", None) else None,
                               dict(t.manual) if t.manual else None, os.path.basename(t.path))
            futs[t] = f
            f.add_done_callback(lambda f, t=t: GLib.idle_add(self._auto_one, gen, tracks, out, t, f))
        if not futs:
            self._auto_finish(gen, tracks, out)

    def _auto_one(self, gen, tracks, out, t, f):
        if gen != getattr(self, "_auto_gen", 0):
            return False                                     # anulowany przebieg – wynik odrzucony
        try:
            out[t] = f.result()
        except Exception as e:  # noqa: BLE001
            out[t] = dict(error=f"{type(e).__name__}: {e}", name=os.path.basename(t.path))
            L.log(f"{os.path.basename(t.path)}: SMART AUTO: {e}", "error", tag="smart")
        self._job_step(os.path.basename(t.path))
        if len(out) == len(tracks):
            self._auto_finish(gen, tracks, out)
        return False

    def smart_auto_cancel(self):
        """Anuluj w trakcie: wyniki odrzucone, nic nie zmienione w projekcie, robocze podglądy usunięte."""
        self._auto_gen = getattr(self, "_auto_gen", 0) + 1
        for f in getattr(self, "_auto_futs", {}).values():
            f.cancel()
        self._auto_futs = {}
        self._auto_pending = None
        if getattr(self, "_role_dlg", None) is not None:          # a role question of the cancelled run
            dlg, self._role_dlg = self._role_dlg, None
            dlg.force_close()
        self.auto_cancel_btn.set_visible(False)
        self.auto_run_btn.set_sensitive(True)
        if getattr(self, "_job", None) and self._job["key"] == "auto_job":
            self._job_end()
        self._auto_status(tr("auto_s_cancelled"))
        self.win.toast(tr("auto_s_cancelled"))
        L.log("SMART AUTO: anulowano – projekt bez zmian", tag="smart")

    # ---------------------------------------------------------------- 0.29 etap 6: balans wokali + ASSISTED
    def _balance_specs(self):
        """What is heard now: every audible vocal (dry + effect at its FX, offset and edits applied, current volume)."""
        objs = self._all() + ([self.backing] if self.backing else [])
        out = []
        for t in self.tracks:
            if t.dry and not t.error and self._audible(t, objs):
                out.append((t, dict(id=t.track_id, name=os.path.basename(t.path), dry=t.dry, wet=t.wet, fx_gain=V.fx_gain(t.fx),
                                    volume_db=t.volume_db, locked=bool(getattr(t, "vol_lock", False) or t.smart_off),
                                    auto_cut=float(getattr(t, "smart_cut", 0.0)))))
        return out

    def _auto_finish(self, gen, tracks, out):
        """Per-track runs done -> measure the lead / ad-libs balance (same job for AUTO and ASSISTED)."""
        from ..engine.intel.auto import balance as BAL
        specs = self._balance_specs()
        # a run over chosen tracks: the other vocals are measured (reference / context) but locked – never changed
        chosen = set(tracks)
        specs = [(t, dict(sp, locked=sp["locked"] or t not in chosen)) for t, sp in specs]
        if len(specs) < 2 or not any(t in chosen for t, _sp in specs):
            return self._auto_after_balance(gen, tracks, out, None, specs)
        # 1.1.0: confirmed user roles go in by track id (priority 1); the engine classifies the rest
        f = self.ex.submit(BAL.plan, [sp for _t, sp in specs], self.manual_roles())

        def got(fu):
            if gen != getattr(self, "_auto_gen", 0):
                return False
            try:
                bal = fu.result()
            except Exception as e:  # noqa: BLE001
                bal = dict(error=str(e)[:200])
                L.log(f"balans wokali: {e}", "error", tag="smart")
            self.set_role_hints(bal)
            q = self._role_questions(bal, specs, chosen) if self.auto_mode == "auto" else []
            if q:                                   # pause BEFORE the balance – Repair / Cleanup results are kept
                self._auto_pending = dict(gen=gen, tracks=tracks, out=out, specs=specs, bal=bal)
                self._role_ask(gen, q)
                return False
            self._auto_after_balance(gen, tracks, out, bal, specs)
            return False
        f.add_done_callback(lambda fu: GLib.idle_add(got, fu))

    # ---------------------------------------------------------------- 1.1.0 etap 5: pytanie o role w SMART AUTO
    def _role_questions(self, bal, specs, chosen):
        """Tracks SMART needs the user for -> [(track, suggested role, reason key)]. Only the problematic ones:
        an unsure lead set, tracks the engine could not confirm, roles waiting for confirmation (changed /
        unverified). Confirmed user roles are never asked again."""
        if not bal or bal.get("error") or not bal.get("tracks"):
            return []
        by_id = {sp.get("id"): t for t, sp in specs}
        need = set(bal.get("needs_confirm") or []) | set(bal.get("ambiguous") or [])
        if bal.get("lead_confidence") != "certain":
            need |= set(bal.get("leads") or [])
        need |= {t.track_id for t, _sp in specs if t.role and t.role.get("state") != RS.OK}
        out = []
        for x in bal["tracks"]:
            t = by_id.get(x.get("id"))
            if t is None or x["id"] not in need or (t.role and t.role.get("state") == RS.OK):
                continue
            if t not in chosen and bal.get("lead_confidence") == "certain":
                continue                                 # a track outside this run is only asked about for the lead
            sug = t.role["role"] if t.role else x.get("role_name", "UNCERTAIN")
            why = ("role_q_changed" if t.role else "role_q_lead" if x["id"] in (bal.get("ambiguous") or [])
                   or x["role"] in ("lead", "lead2") else "role_q_unsure")
            out.append((t, sug, why))
        return out

    def _role_ask(self, gen, q):
        """GUI question (never in the pool): one role per problematic track, prefilled with SMART's guess.
        Continue = save the roles (one Undo step) and resume; Cancel = resume WITHOUT risky balance changes."""
        d = Adw.AlertDialog(heading=tr("role_q_title"), body=tr("role_q_body"))
        grp = Adw.PreferencesGroup()
        rows = []
        for t, sug, why in q:
            row = Adw.ComboRow(title=os.path.basename(t.path), subtitle=tr(why),
                               model=Gtk.StringList.new([tr("role_" + k) for k in RS.ROLE_NAMES]))
            row.set_selected(RS.ROLE_NAMES.index(sug) if sug in RS.ROLE_NAMES else RS.ROLE_NAMES.index("UNCERTAIN"))
            grp.add(row)
            rows.append((t, row))
        d.set_extra_child(grp)
        d.add_response("cancel", tr("role_q_cancel"))
        d.add_response("save", tr("role_q_save"))
        d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("save")
        d.set_close_response("cancel")
        self._auto_status(tr("role_q_status"))

        def resp(_d, r):
            self._role_dlg = None
            if r == "save":
                self._role_answer(gen, {t: RS.ROLE_NAMES[row.get_selected()] for t, row in rows})
            else:
                self._role_answer(gen, None)
        d.connect("response", resp)
        self._role_dlg = d
        self._role_rows = rows
        d.present(self.win)

    def _role_answer(self, gen, answers):
        """Resume the SAME run: per-track results (Repair / Cleanup) are reused, only the balance is measured again."""
        from ..engine.intel.auto import balance as BAL
        pend = getattr(self, "_auto_pending", None)
        if not pend or pend["gen"] != gen or gen != getattr(self, "_auto_gen", 0):
            return
        self._auto_pending = None
        tracks, out, specs = pend["tracks"], pend["out"], pend["specs"]
        if answers is None:                              # cancelled: nothing risky, roles untouched, report says why
            bal = dict(pend["bal"], roles_unresolved=True)
            L.log("SMART AUTO: pytanie o role anulowane – balans bez ryzykownych zmian", tag="smart")
            return self._auto_after_balance(gen, tracks, out, self._bal_safe(bal), specs)
        answers = {t: r for t, r in answers.items() if t in self.tracks}
        if answers:
            self.set_roles(answers)
            self._role_sync()
        L.log(f"SMART AUTO: role od użytkownika ({len(answers)}) – wznowienie od balansu", tag="smart")
        live = {t for t, _sp in specs}
        specs = [(t, sp) for t, sp in specs if t in self.tracks and t in live]
        f = self.ex.submit(BAL.plan, [sp for _t, sp in specs], self.manual_roles())

        def got(fu):
            if gen != getattr(self, "_auto_gen", 0):
                return False
            try:
                bal = fu.result()
            except Exception as e:  # noqa: BLE001
                bal = dict(error=str(e)[:200])
            bal = dict(bal, roles_asked=sorted(os.path.basename(t.path) for t in answers))
            self.set_role_hints(bal)
            self._auto_after_balance(gen, tracks, out, bal, specs)    # never asks twice in one run
            return False
        f.add_done_callback(lambda fu: GLib.idle_add(got, fu))

    @staticmethod
    def _bal_safe(bal):
        """Cancelled question: keep only cuts of tracks SMART is sure about AND whose lead is sure."""
        if bal.get("lead_confidence") == "certain":
            return bal
        b = dict(bal, tracks=[dict(x, cut=0.0, rel_after=x.get("rel"), after=x.get("level"),
                                   reason=x["reason"] if x["role"] in ("lead", "lead2") else "bal_skip_uncertain")
                              for x in bal["tracks"]], nothing=True, reason="bal_r_lead_unsure")
        return b

    def _auto_after_balance(self, gen, tracks, out, bal, specs):
        if self.auto_mode == "assisted":
            return self._assist_plan(gen, tracks, out, bal, specs)
        cuts = {}
        if bal and not bal.get("error"):
            names = {sp["name"]: t for t, sp in specs}
            cuts = {names[x["name"]]: x["cut"] for x in bal["tracks"] if x["cut"] > 0 and x["name"] in names}
        self._auto_present(gen, tracks, out, bal, cuts)

    def _auto_present(self, gen, tracks, out, bal, cuts, decided=None):
        """Report + Accept / Reject. cuts {track: dB} = balance changes; decided = ASSISTED choices (report)."""
        from ..engine import report as RP
        from .smart_report import SmartReport
        self.auto_cancel_btn.set_visible(False)
        self.auto_run_btn.set_sensitive(True)
        self._job_end()
        self._auto_futs = {}
        reps, plan = [], {}
        for t in tracks:
            r = out.get(t) or dict(error="?", name=os.path.basename(t.path))
            reps.append(RP.vocal_auto(os.path.basename(t.path), r, tr))
            if r.get("after") and (r.get("repaired") or r.get("op")):
                plan[t] = r
        previews = [r["after"] for r in out.values() if r.get("after")]
        if bal is not None:
            reps.append(RP.vocal_balance(bal, {os.path.basename(t.path): c for t, c in cuts.items()}, tr, decided))
        changes = bool(plan) or bool(cuts)
        self._auto_status(tr("auto_s_result") if changes else tr("auto_s_done"))
        if len(reps) > 1:
            reps.insert(0, RP.vocal_auto_summary(reps, tr, len(plan) + len(cuts)))

        def drop_previews():
            for p in previews:
                try:
                    os.remove(p)
                except OSError:
                    pass

        def accept(_i):
            res = {t: dict(new=r.get("repaired"), op=r.get("op"), repair=r.get("rep") or [])
                   for t, r in plan.items() if t in self.tracks}
            for t, r in res.items():
                if r["new"] == t.repaired:
                    r["new"] = None
                if r["op"] and any(o[0] == "clean" for o in t.ops):
                    r["op"] = None
            self._sc_prev = {}
            entries = self._smart_clean_apply(list(res), res, show=False, push=False)
            for t, c in cuts.items():                        # balance: the existing track volume (one batch too)
                if t in self.tracks and c > 0:
                    entries.append(("volume", t, t.volume_db))
                    entries.append(("smart_cut", t, t.smart_cut))           # total automatic lowering (undoable)
                    t.smart_cut = round(t.smart_cut + c, 2)
                    self._quiet += 1
                    try:
                        t.w["vol"].set_value(round((t.volume_db - c) * 2) / 2)
                    finally:
                        self._quiet -= 1
                    t.bal_sig = t.volume_db
            if entries:                                      # Repair + Cleanup + balance = ONE Ctrl+Z
                self._push_undo(("batch", tuple(entries), None) if len(entries) > 1 else entries[0])
                self.mixer.update_volumes()
            for t in res:                                    # znak „SMART AUTO zastosowany” (liczony ze stanu ścieżki)
                t.auto_sig = (t.repaired, plan[t].get("op"))
            self._auto_last = dict(changed=set(res), checked={t for t in tracks if not (out.get(t) or {}).get("skip")
                                                              and not (out.get(t) or {}).get("error")})
            drop_previews()
            self._auto_status(tr("auto_s_accepted"))
            self._auto_refresh()
            self.win.toast(tr("auto_accepted", n=len(res)))
            L.log(f"SMART: zaakceptowano {len(res)} wokali + balans {len(cuts)} ścieżek ({len(entries)} zmian, jeden krok cofania)", tag="smart")
            return False

        def reject(_i):
            from .smart_report import remove_items
            drop_previews()
            used = {t.repaired for t in self.tracks if t.repaired}
            gone = [RP.cleanup_item(r["repaired"], "cache", "") for r in plan.values()
                    if r.get("repaired") and r["repaired"] not in used]
            remove_items(gone, self.win.protected_paths())
            self._auto_status(tr("auto_s_rejected"))
            self.win.toast(tr("auto_rejected"))
            return False
        self._auto_plan = plan
        d = SmartReport(self.win, reps, on_accept=accept if changes else None, on_reject=reject if changes else None,
                        accept_label=tr("auto_accept"), reject_label=tr("auto_reject"))
        if not changes:
            d.connect("close-request", lambda *_: (drop_previews(), False)[1])
            self._auto_last = dict(changed=set(), checked={t for t in tracks if not (out.get(t) or {}).get("skip")
                                                           and not (out.get(t) or {}).get("error")})
            self._auto_refresh()
        self._auto_dialog = d
        d.present()

    def _assist_plan(self, gen, tracks, out, bal, specs):
        """SMART ASSISTED: the same analysis as AUTO, shown as a plan – nothing is applied before the user decides."""
        from ..engine import report as RP
        from .assisted_plan import AssistedPlan
        self._job_end()
        self.auto_cancel_btn.set_visible(False)
        self.auto_run_btn.set_sensitive(True)
        groups = []
        for t in tracks:
            r = out.get(t) or {}
            name = os.path.basename(t.path)
            items = []
            if r.get("skip") or r.get("error"):
                items.append(dict(id=f"i:{name}", info=True, text=tr(r["skip"]) if r.get("skip") else tr("auto_rec_error")))
            else:
                v = r.get("verify") or {}
                ok_ = v.get("status") == "verified"
                if r.get("repaired"):
                    n = sum(x["n"] for x in r.get("rep") or [] if x["fixed"])
                    items.append(dict(id=f"r:{name}", text=tr("asp_repair", n=n), why=tr("asp_repair_why"), safe=ok_,
                                      risk=None if ok_ else tr("asp_risk_verify")))
                elif r.get("rep") is not None:
                    items.append(dict(id=f"ir:{name}", info=True, text=tr("asp_no_repair")))
                if r.get("op"):
                    op = r["op"]
                    items.append(dict(id=f"c:{name}", text=tr("asp_clean", h=op[1], g=len(op[3])), why=tr("asp_clean_why"),
                                      safe=ok_, risk=None if ok_ else tr("asp_risk_verify")))
                elif "clean" in r:
                    items.append(dict(id=f"ic:{name}", info=True, text=tr("asp_no_clean")))
            items.append(dict(id=f"p:{name}", info=True, text=tr("asp_preset_kept", p=tr("vp_" + t.preset))))
            groups.append(dict(title=name, subtitle=tr("asp_track_sub"), items=items))
        bal_items = []
        if bal and not bal.get("error") and bal.get("lead_confidence") not in (None, "certain"):
            bal_items_pre = [dict(id="bi:lead_unsure", info=True, text=tr("bal_r_lead_unsure"), why=tr("role_q_hint"))]
        else:
            bal_items_pre = []
        bal_items.extend(bal_items_pre)
        if bal and not bal.get("error") and not bal.get("reason") == "bal_r_no_lead":
            for x in bal["tracks"]:
                role = tr("bal_role_" + x["role"]) + (" · " + tr("role_src_user") if x.get("source") == "user" else "")
                if x["role"] in ("lead", "lead2"):
                    bal_items.append(dict(id=f"bi:{x['name']}", info=True, text=f"{x['name']} – {role}",
                                          why=tr("bal_lead_ref", l=x["level"])))
                elif x["role"] == "double":                      # a double keeps its proportion unless the user says so
                    bal_items.append(dict(id=f"b:{x['name']}", text=tr("asp_bal_double", n=x["name"]), value=2.0,
                                          vmin=0.0, vmax=12.0, unit="dB", safe=False, checked=False,
                                          why=tr("bal_rel", b=x["rel"], a=x["rel"]), risk=None))
                elif x["cut"] > 0:
                    bal_items.append(dict(id=f"b:{x['name']}", text=tr("asp_bal_cut", n=x["name"], r=role), value=x["cut"],
                                          vmin=0.0, vmax=12.0, unit="dB", safe=True,
                                          why=tr("bal_rel", b=x["rel"], a=x["rel_after"])))
                elif not x["certain"] and x["role"] != "lead":
                    bal_items.append(dict(id=f"b:{x['name']}", text=tr("asp_bal_unsure", n=x["name"], r=role), value=6.0,
                                          vmin=0.0, vmax=12.0, unit="dB", safe=False, checked=False,
                                          why=tr("bal_rel", b=x["rel"], a=round(x["rel"] - 6.0, 1)),
                                          risk=tr("asp_bal_risk")))
                else:
                    bal_items.append(dict(id=f"bi:{x['name']}", info=True, text=f"{x['name']} – {role}",
                                          why=RP.auto_reason(x["reason"], tr)))
            if bal.get("group_before") is not None:
                bal_items.append(dict(id="bi:group", info=True, text=tr("bal_group", b=bal["group_before"], a=bal["group_after"])))
        elif bal is not None:
            bal_items.append(dict(id="bi:none", info=True, text=tr("bal_r_no_lead") if bal and bal.get("reason") == "bal_r_no_lead"
                                  else tr("bal_err")))
        if bal_items:
            groups.append(dict(title=tr("bal_title"), subtitle=tr("bal_sub"), items=bal_items))
        self._auto_status(tr("asp_s_plan"))

        def run(sel):
            self._assist_execute(gen, tracks, out, bal, specs, sel)

        def reject():
            for r in out.values():
                if r.get("after"):
                    try:
                        os.remove(r["after"])
                    except OSError:
                        pass
            self._auto_status(tr("asp_s_rejected"))
            self.win.toast(tr("asp_rejected"))
        d = AssistedPlan(self.win, tr("asp_title_vocal"), tr("asp_intro"), groups, run, reject)
        self._assist_dialog = d
        d.present()

    def _assist_execute(self, gen, tracks, out, bal, specs, sel):
        """Only the approved operations: Repair / Cleanup per track (a subset is verified again), balance with the
        user's values (re-measured). Then the usual report with Before/After and Accept / Reject of the whole result."""
        from ..engine.intel.auto import balance as BAL
        from ..engine.intel.auto import vocal as AV
        out2, jobs_ = {}, []
        for t in tracks:
            r = dict(out.get(t) or {})
            name = os.path.basename(t.path)
            use_r, use_c = bool(sel.get(f"r:{name}")), bool(sel.get(f"c:{name}"))
            if r.get("skip") or r.get("error") or not (r.get("repaired") or r.get("op")):
                out2[t] = r
                continue
            had = (bool(r.get("repaired")), bool(r.get("op")))
            r["decided"] = dict(repair=use_r if had[0] else None, clean=use_c if had[1] else None)
            if not r.get("repaired"):
                use_r = False
            if not r.get("op"):
                use_c = False
            if (use_r, use_c) == had:
                out2[t] = r                                 # exactly the verified set
                continue
            if r.get("after"):
                try:
                    os.remove(r["after"])
                except OSError:
                    pass
            if not (use_r or use_c):
                r.update(repaired=None, op=None, after=None, lufs_after=None)
                out2[t] = r
                continue
            jobs_.append((t, r, self.ex.submit(AV.verify_choice, t.path, r["repaired"] if use_r else None,
                                               r["op"] if use_c else None, r["run_id"] + ("r" if use_r else "") + ("c" if use_c else ""))))
        fixed = {}
        names = {sp["name"]: t for t, sp in specs}
        for x in (bal or {}).get("tracks", []):
            if x["name"] in names and x["role"] not in ("lead", "lead2"):
                k = f"b:{x['name']}"
                fixed[x["name"]] = sel.get(k) if k in sel else (None if x["cut"] > 0 or not x["certain"] else 0.0)
        left = [len(jobs_) + (1 if bal and not bal.get("error") and fixed else 0)]
        bal2 = [bal]
        self._job_start("asp_job", max(1, left[0]))

        def done():
            left[0] -= 1
            self._job_step()
            if left[0] <= 0 and gen == getattr(self, "_auto_gen", 0):
                cuts = {}
                b = bal2[0]
                if b and not b.get("error"):
                    cuts = {names[x["name"]]: x["cut"] for x in b["tracks"] if x["cut"] > 0 and x["name"] in names}
                self._auto_present(gen, tracks, out2, b, cuts, decided=sel)
            return False
        for t, r, f in jobs_:
            def got(fu, t=t, r=r):
                try:
                    v = fu.result()
                    r.update(v)
                except Exception as e:  # noqa: BLE001
                    r.update(error=str(e)[:200])
                if not r.get("after"):
                    r.update(repaired=None, op=None)
                out2[t] = r
                return done()
            f.add_done_callback(lambda fu, got=got: GLib.idle_add(got, fu))
        if bal and not bal.get("error") and fixed:
            fb = self.ex.submit(BAL.plan, [sp for _t, sp in specs], self.manual_roles(), fixed)

            def gotb(fu):
                try:
                    bal2[0] = fu.result()
                    bal2[0]["assisted"] = True
                except Exception as e:  # noqa: BLE001
                    bal2[0] = dict(error=str(e)[:200])
                return done()
            fb.add_done_callback(lambda fu: GLib.idle_add(gotb, fu))
        if left[0] == 0:
            left[0] = 1
            done()

    # ================================================================ postęp operacji SMART (dolny pasek)
    def _job_start(self, key, total):
        self._job = dict(key=key, total=max(1, total), done=0, name="")
        self.progress.set_visible(True)
        self._job_show()

    def _job_step(self, name=""):
        j = getattr(self, "_job", None)
        if j:
            j["done"] = min(j["total"], j["done"] + 1)
            j["name"] = name
            self._job_show()

    def _job_show(self):
        j = self._job
        self.progress.set_fraction(j["done"] / j["total"])
        self.status.set_text(tr(j["key"], d=j["done"], n=j["total"]) + (f" – {j['name']}" if j["name"] else ""))

    def _job_end(self):
        self._job = None
        self.progress.set_visible(False)
        self._update()

    def _job_busy_toast(self):
        j = getattr(self, "_job", None)
        self.win.toast(tr("rp_still", d=j["done"], n=j["total"]) if j else tr("sc_busy"))

    # ================================================================ Analizuj wszystkie wokale -> Zastosuj
    def smart_analyze_all(self, tracks=None):
        """Efekty → SMART: analizuj wszystkie wokale. Analiza (Smart Vocal, Repair, Cleanup, Doctor) bez żadnych zmian
        w projekcie -> jeden raport: podsumowanie + strona każdego wokalu. Zastosuj = zaznaczone wokale naraz
        (jeden krok Ctrl+Z); Odrzuć = nic nie zmienia, kopie robocze z analizy są sprzątane."""
        from ..engine import cleanup as CLm
        from ..engine import doctor as D
        from ..engine import smart as SM
        tracks = [t for t in (self.tracks if tracks is None else tracks) if t in self.tracks and not t.error]
        if not tracks:
            self.win.toast(tr("dr_no_vocals"))
            return
        if getattr(self, "_an_running", False) or getattr(self, "_sc_running", False):
            self._job_busy_toast()
            return
        self._an_running = True
        self.win.toast(tr("rp_an_busy", n=len(tracks)))
        data = {t: {} for t in tracks}
        jobs_ = []
        for t in tracks:
            jobs_.append((t, "clean", self.ex.submit(CLm.analyze_track, t.path)))
            jobs_.append((t, "smart", self.ex.submit(SM.report_data, self._src(t), t.preset, self.fs,
                                                     dict(t.manual or self.manual) if t.preset == "manual" else None,
                                                     not t.smart_off, os.path.basename(t.path))))
            jobs_.append((t, "doctor", self.ex.submit(D.check_path, t.path, "vocal")))
        left = [len(jobs_)]
        self._job_start("rp_job_analyze", len(tracks))

        def got(t, kind, f):
            try:
                data[t][kind] = f.result()
            except Exception as e:  # noqa: BLE001
                data[t][kind + "_error"] = str(e)
            left[0] -= 1
            if len(data[t]) >= 3:                              # wszystkie 3 analizy tego wokalu gotowe
                self._job_step(os.path.basename(t.path))
            if left[0] == 0:
                self._an_running = False
                self._job_end()
                self._analyze_show(tracks, data)
            return False
        for t, kind, f in jobs_:
            f.add_done_callback(lambda f, t=t, k=kind: GLib.idle_add(got, t, k, f))

    def _analyze_show(self, tracks, data):
        from ..engine import report as RP
        from .smart_report import SmartReport, remove_items
        reps, plan = [], {}
        for t in tracks:
            d = data[t]
            if "clean" in d:
                out, rep, op, res = d["clean"]
                already = any(o[0] == "clean" for o in t.ops)
                c = dict(repair=rep, op=None if already else op, clean=res, already=already, new=out)
                plan[t] = c
            else:
                c = dict(error=d.get("clean_error", "?"))
            doc = d["doctor"][1] if "doctor" in d else None
            reps.append(RP.vocal_plan(os.path.basename(t.path), d.get("smart"), c if "clean" in d else None, doc, tr))
            reps[-1]["charts"] = dict(before=self._src(t), after=t.dry if t.dry and os.path.exists(t.dry) else None)
            self.win.assistant_note("smart", t.path, preset=t.preset, smart_off=t.smart_off, score=reps[-1].get("score"))
            if doc is not None:
                self.win.assistant_note("doctor:vocal", t.path)
        used = {t.repaired for t in self.tracks if t.repaired}
        copies = [c["new"] for c in plan.values() if c.get("new") and c["new"] not in used]
        gone = [RP.cleanup_item(p, "cache", tr("rp_cl_repair_copy", name=os.path.basename(p))) for p in dict.fromkeys(copies)]
        summ = RP.plan_summary(reps, tr, cleanup=dict(on_reject=gone))
        dlg = [None]

        def apply(_i):
            inc = dlg[0].include
            chosen = [t for n, t in enumerate(tracks) if inc[n + 1] and t in plan and t in self.tracks]
            res = {t: dict(plan[t]) for t in chosen}
            for t in chosen:                                       # już zastosowana kopia -> brak nowego kroku
                if res[t].get("new") == t.repaired:
                    res[t]["new"] = None
            self._sc_prev = {}
            entries = self._smart_clean_apply(chosen, res, show=False)
            skipped = [t for t in tracks if t not in chosen]
            unused = [x for x in gone if x["path"] not in {res[t].get("new") for t in chosen}]
            n, size, sk = remove_items(unused, self.win.protected_paths())
            self.win.toast(tr("rp_applied", n=len(chosen), steps=len(entries)) +
                           (" · " + tr("rp_cl_done", n=n, size=RP.mb(size)) if n else "") +
                           (" · " + tr("rp_cl_kept", n=sk) if sk else ""))
            L.log(f"SMART: zastosowano dla {len(chosen)} wokali, pominięto {len(skipped)}", tag="smart")
            return False

        def reject(_i):
            n, size, sk = remove_items(gone, self.win.protected_paths())
            self.win.toast(tr("rp_rejected") + (" · " + tr("rp_cl_done", n=n, size=RP.mb(size)) if n else "") +
                           (" · " + tr("rp_cl_kept", n=sk) if sk else ""))
            return False
        dlg[0] = SmartReport(self.win, [summ] + reps, on_accept=apply, on_reject=reject,
                             accept_label=tr("rp_apply_all"), reject_label=tr("rp_reject"))
        self._an_dialog = dlg[0]
        dlg[0].present()

    # ================================================================ raport SMART (Smart Vocal Processing 0.23)
    def smart_report(self, tracks=None, start=0):
        """Efekty → Raport SMART / menu ścieżki: co wykryto, co Smart zmienił, przed / po. Bez ponownej obróbki,
        jeśli nic się nie zmieniło (render z cache). Odrzuć = wyłącz korekty SMART dla tej ścieżki (Ctrl+Z cofa)."""
        from ..engine import smart as SM
        tracks = [t for t in (self.tracks if tracks is None else tracks) if t in self.tracks and not t.error]
        if not tracks:
            self.win.toast(tr("dr_no_vocals"))
            return
        self.win.toast(tr("rp_busy"))
        if not getattr(self, "_job", None):
            self._job_start("rp_job_report", len(tracks))
        futs = []
        for t in tracks:
            futs.append(self.ex.submit(SM.report_data, self._src(t), t.preset, self.fs,
                                       dict(t.manual or self.manual) if t.preset == "manual" else None,
                                       not t.smart_off, os.path.basename(t.path)))
        out = {}

        def one(t, f):
            try:
                out[t] = f.result()
            except Exception as e:  # noqa: BLE001
                out[t] = dict(error=str(e), name=os.path.basename(t.path))
            self._job_step(os.path.basename(t.path))
            if len(out) == len(tracks):
                if getattr(self, "_job", None) and self._job["key"] == "rp_job_report":
                    self._job_end()
                self._smart_report_show(tracks, out)
            return False
        for t, f in zip(tracks, futs):
            f.add_done_callback(lambda f, t=t: GLib.idle_add(one, t, f))

    def _smart_report_show(self, tracks, data):
        from ..engine import report as RP
        from ..engine.assistant import status
        from .smart_report import SmartReport
        reps = []
        for t in tracks:
            d = data[t]
            if d.get("error"):
                reps.append(RP.finish(dict(title="SMART AUDIO REPORT", context=tr("rp_ctx_vocal"), subject=d["name"],
                                           status="error", diagnostics=[], result=[],
                                           actions=[dict(text=d["error"], kind="failed")]), tr, scored=False))
                continue
            prev = (self.win.asst_done.get("smart") or {}).get(t.path)
            same = (status(self.win.asst_done, "smart", t.path) == "done" and prev.get("preset") == t.preset
                    and prev.get("smart_off") == t.smart_off)
            hist = tr("rp_hist_same") if same else (tr("rp_hist_changed") if prev else None)
            rp = RP.vocal_smart(d, tr, hist)
            rp["charts"] = dict(before=self._src(t), after=t.dry if t.dry and os.path.exists(t.dry) else None,
                                after_label=tr("vp_" + t.preset) if t.preset in V.TRACK_ORDER else None)
            if same:
                rp["status"] = "unchanged"
            reps.append(rp)
            self.win.assistant_note("smart", t.path, preset=t.preset, smart_off=t.smart_off, score=rp.get("score"))

        def reject(i):
            t = tracks[i]
            if t not in self.tracks:
                return False
            self._push_undo(("smart_off", t, t.smart_off))
            t.smart_off = not t.smart_off
            for o in [t] + t.clips:
                self._render(o)
            self.win.toast(tr("rp_off_done" if t.smart_off else "rp_on_done", name=os.path.basename(t.path)))
            return False
        off = any(t.smart_off for t in tracks)
        d = SmartReport(self.win, reps, on_accept=lambda _i: None, on_reject=reject,
                        reject_label=tr("rp_reenable") if off and len(tracks) == 1 else None)
        self._sr_dialog = d
        d.present()

    def manual_dialog(self):
        """Efekty → Mastering → Ręczny: suwaki dla ZAZNACZONEGO wokalu, z podglądem (jak efekty w Audacity)."""
        items, span = self._sel_tracks()
        t = next((o for o, _a, _b in items if o is not self.backing), None) or self.timeline.selected
        if isinstance(t, Clip):
            t = t.parent
        if t not in self.tracks:
            self.win.toast(tr("mdl_need_track"))
            return
        m = dict(t.manual or self.manual)
        off = t.offset_ms / 1000
        if span:
            a, b = max(0.0, span[0] - off), max(0.0, span[1] - off)
        else:
            a = max(0.0, self.timeline.position - off)
            b = a + 10.0
        d = Adw.Dialog(title=tr("mdl_title"), content_width=860, content_height=560)
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=tr("cancel"))
        ok = Gtk.Button(label=tr("mdl_apply"), css_classes=["suggested-action"])
        hb.pack_start(cancel)
        hb.pack_end(ok)
        tv.add_top_bar(hb)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for mm in ("top", "bottom", "start", "end"):
            getattr(body, f"set_margin_{mm}")(14)
        # pasek podglądu: ▶  nazwa ścieżki · długość fragmentu   [↶]
        top = Gtk.Box(spacing=10)
        prev_btn = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                              css_classes=["circular", "suggested-action"], tooltip_text=tr("si_preview"))
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        nm = Gtk.Label(label=os.path.basename(t.path), xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        nm.add_css_class("heading")
        sub = Gtk.Label(label=tr("mdl_sub", d=f"{b - a:.1f}"), xalign=0)
        sub.add_css_class("dim-label")
        sub.add_css_class("caption")
        info.append(nm)
        info.append(sub)
        rst = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER, tooltip_text=tr("mk_reset"))
        rst.add_css_class("flat")
        for w in (prev_btn, info, rst):
            top.append(w)
        body.append(top)
        cols = Gtk.Grid(column_spacing=10, row_spacing=10, column_homogeneous=True)
        scales = {}
        for i, (title, keys) in enumerate(self.TILES):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, css_classes=["card"])
            for mm in ("top", "bottom", "start", "end"):
                getattr(card, f"set_margin_{mm}")(0)
            inner = Gtk.Grid(column_spacing=8, row_spacing=0)
            for mm in ("top", "bottom"):
                getattr(inner, f"set_margin_{mm}")(8)
            for mm in ("start", "end"):
                getattr(inner, f"set_margin_{mm}")(12)
            h = Gtk.Label(label=tr(title), xalign=0, margin_bottom=2)
            h.add_css_class("heading")
            inner.attach(h, 0, 0, 3, 1)
            for r, k in enumerate(keys, start=1):
                lo, hi, step = V.MANUAL_RANGES[k]
                name = Gtk.Label(label=tr("mk_" + k), xalign=0, width_chars=12, ellipsize=Pango.EllipsizeMode.END)
                name.add_css_class("caption")
                sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
                sc.set_draw_value(False)
                sc.set_hexpand(True)
                sc.set_value(m[k])
                val = Gtk.Label(xalign=1, width_chars=7)
                val.add_css_class("caption")
                val.add_css_class("numeric")
                val.set_text(self._fmt_manual(k, m[k]))
                sc.connect("value-changed", lambda s_, k=k, val=val: val.set_text(
                    self._fmt_manual(k, round(s_.get_value() / V.MANUAL_RANGES[k][2]) * V.MANUAL_RANGES[k][2])))
                inner.attach(name, 0, r, 1, 1)
                inner.attach(sc, 1, r, 1, 1)
                inner.attach(val, 2, r, 1, 1)
                scales[k] = sc
            card.append(inner)
            cols.attach(card, i % 2, i // 2, 1, 1)
        body.append(cols)
        rst.connect("clicked", lambda *_: [sc.set_value(V.MANUAL_DEFAULT[k]) for k, sc in scales.items()])
        tv.set_content(Gtk.ScrolledWindow(child=body, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True))
        d.set_child(tv)
        from gi.repository import Gst
        player = {"p": None}

        def values():
            return {k: round(sc.get_value() / V.MANUAL_RANGES[k][2]) * V.MANUAL_RANGES[k][2]
                    for k, sc in scales.items()}

        def stop_preview():
            if player["p"] is not None:
                player["p"].set_state(Gst.State.NULL)
                player["p"] = None
            prev_btn.set_icon_name("media-playback-start-symbolic")

        def preview(*_):
            if player["p"] is not None:
                return stop_preview()
            if self.mixer.playing:
                self.mixer.pause()
            sub.set_text(tr("rendering"))
            prev_btn.set_sensitive(False)

            def got(f):
                prev_btn.set_sensitive(True)
                try:
                    path = f.result()
                except Exception as e:  # noqa: BLE001
                    sub.set_text(str(e)[:80])
                    return False
                sub.set_text(tr("mdl_sub", d=f"{b - a:.1f}"))
                pb = Gst.ElementFactory.make("playbin", None)
                pb.set_property("uri", Gio.File.new_for_path(path).get_uri())
                bus = pb.get_bus()
                bus.add_signal_watch()
                bus.connect("message::eos", lambda *_: stop_preview())
                pb.set_state(Gst.State.PLAYING)
                player["p"] = pb
                prev_btn.set_icon_name("media-playback-stop-symbolic")
                return False
            self.ex.submit(V.render_preview, t.path, self.fs, values(), a, b, t.fx).add_done_callback(
                lambda f: GLib.idle_add(got, f))
        prev_btn.connect("clicked", preview)

        def apply(*_):
            vals = values()
            stop_preview()
            d.close()
            for o in [t] + t.clips:
                o.manual = dict(vals)
            L.log(f"{os.path.basename(t.path)}: Ręczny (własne ustawienia)", tag="ui")
            if t.preset != "manual":
                t.w["dd"].set_selected(V.TRACK_ORDER.index("manual"))   # -> _on_track_preset -> render
            else:
                self._render(t)
            for c in t.clips:
                c.preset = "manual"
                self._render(c)
            self.win.toast(tr("mdl_done", name=os.path.basename(t.path)))
        ok.connect("clicked", apply)
        cancel.connect("clicked", lambda *_: d.close())
        d.connect("closed", lambda *_: stop_preview())
        d.present(self.win)

    def scratch_intro_dialog(self):
        """Selected vocal track -> realistic DJ scratch of its first word at the start, rest of the vocal kept."""
        from ..engine import dj as DJ
        items, span = self._sel_tracks()                   # selection (track or clip) first, else the clicked clip/track
        t = region = None
        if items:                                          # the object you actually HEAR there (track or pasted clip)
            region = span
            t = max((o for o, _a, _b in items), key=lambda o: self._loudness_in(o, span))
        else:
            t = self.timeline.selected
            if isinstance(t, Clip):
                region = self._clip_span(t)
            elif t not in self.tracks:
                t = None
        if t is None:
            self.win.toast(tr("si_need_track"))
            return
        targets = [o for o, _a, _b in items] or [t]
        d = Adw.AlertDialog(heading=tr("si_title"), body=tr("si_body", name=os.path.basename(t.path)))
        grp = Adw.PreferencesGroup()
        places = ["drop", "replace", "before"]
        place = Adw.ComboRow(title=tr("si_place"), model=Gtk.StringList.new([tr("si_place_" + p) for p in places]))
        bars_opts = [1, 2, 4, 8]
        bars = Adw.ComboRow(title=tr("si_bars"), model=Gtk.StringList.new([tr("si_bars_" + str(b)) for b in bars_opts]))
        bars.set_selected(1)
        modes = DJ.AUTO_MODES
        tech = Adw.ComboRow(title=tr("si_tech"), model=Gtk.StringList.new([tr("dj_t_" + m) for m in modes]))
        reach = Adw.SpinRow.new_with_range(0.1, 0.8, 0.05)
        reach.set_title(tr("dj_reach"))
        reach.set_subtitle(tr("si_reach_sub"))
        reach.set_value(0.35)
        for r in (place, bars, tech, reach):
            grp.add(r)

        def sync_place(*_):
            drop = places[place.get_selected()] == "drop"
            bars.set_sensitive(not drop)
            bars.set_subtitle(tr("si_bars_drop") if drop else "")
        place.connect("notify::selected", sync_place)
        sync_place()
        prev_row = Adw.ActionRow(title=tr("si_preview"), subtitle=tr("si_preview_sub"))
        prev_btn = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                              css_classes=["circular", "suggested-action"], tooltip_text=tr("si_preview"))
        prev_row.add_suffix(prev_btn)
        grp.add(prev_row)
        d.set_extra_child(grp)
        player = {"p": None}
        from gi.repository import Gst

        def stop_preview():
            if player["p"] is not None:
                player["p"].set_state(Gst.State.NULL)
                player["p"] = None
                prev_btn.set_icon_name("media-playback-start-symbolic")

        def job_args(preview):
            b = self.backing
            src, off = self._intro_source(t, region)
            return (src, off, b.path if b else None, (b.offset_ms / 1000) if b else 0.0,
                    bars_opts[bars.get_selected()], modes[tech.get_selected()], places[place.get_selected()],
                    reach.get_value(), SC.OUT_DIR, region, preview)

        def preview(*_):
            if player["p"] is not None:
                return stop_preview()
            prev_row.set_subtitle(tr("si_working"))
            prev_btn.set_sensitive(False)

            def got(f):
                prev_btn.set_sensitive(True)
                try:
                    path = f.result()[0]
                except Exception as e:  # noqa: BLE001
                    prev_row.set_subtitle(tr("si_silent") if "silent" in str(e) else str(e))
                    return False
                prev_row.set_subtitle(tr("si_preview_sub"))
                pb = Gst.ElementFactory.make("playbin", None)
                pb.set_property("uri", Gio.File.new_for_path(path).get_uri())
                bus = pb.get_bus()
                bus.add_signal_watch()
                bus.connect("message::eos", lambda *_: stop_preview())
                pb.set_state(Gst.State.PLAYING)
                player["p"] = pb
                prev_btn.set_icon_name("media-playback-stop-symbolic")
                return False
            self.ex.submit(DJ.intro_job, *job_args(True)).add_done_callback(lambda f: GLib.idle_add(got, f))
        prev_btn.connect("clicked", preview)
        d.add_response("cancel", tr("cancel"))
        d.add_response("ok", tr("si_apply"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def resp(_d, r):
            stop_preview()
            if r != "ok":
                return
            args = job_args(False)
            off = args[1]
            self.win.toast(tr("si_working"))
            fut = self.ex.submit(DJ.intro_job, *args)
            want = places[place.get_selected()]
            fut.add_done_callback(lambda f: GLib.idle_add(self._intro_ready, f, t, want, off, targets))
        d.connect("response", resp)
        d.present(self.win)

    @staticmethod
    def _loudness_in(o, span):
        """RMS of the mixer file (timeline-aligned, edits applied) inside span – 0 if not rendered."""
        try:
            info = sf.info(o.dry)
            a, b = int(span[0] * info.samplerate), int(span[1] * info.samplerate)
            x, _ = sf.read(o.dry, start=a, stop=max(a + 1, b), dtype="float32", always_2d=True)
            return float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
        except Exception:  # noqa: BLE001
            return 0.0

    def _intro_source(self, o, region):
        """What you hear: the mixer file (timeline time, offset 0) when it has sound there,
        else the original recording (file time + offset)."""
        if o.dry and os.path.exists(o.dry) and (region is None or self._loudness_in(o, region) > 1e-4):
            return o.dry, 0.0
        return o.path, o.offset_ms / 1000

    def _intro_ready(self, fut, track, want="replace", src_off=0.0, targets=None):
        try:
            path, at, silence, bpm = fut.result()
        except Exception as e:  # noqa: BLE001
            self.win.toast(tr("si_silent") if "silent" in str(e) else str(e))
            return False
        if silence:                     # job time -> timeline -> each track's/clip's own time (all in the selection)
            a_, b_ = silence[0] + src_off, silence[1] + src_off
            self._edit_many([(o, ["silence", max(0.0, a_ - o.offset_ms / 1000), max(0.0, b_ - o.offset_ms / 1000)])
                             for o in (targets or [track])])
        self.add_dj_take(path, at)
        msg = tr("si_done", at=C.fmt_dur(at), bpm=f"{bpm:.1f}")
        self.win.toast(tr("si_fallback") + " " + msg if (silence and want == "before") else msg)
        return False

    def add_dj_take(self, path, at=0.0):
        """Recorded DJ take -> new Sample track at 0:00 (beat and acapella are already inside)."""
        if len(self.tracks) >= MAX_TRACKS:
            self.win.toast(f"Max {count(MAX_TRACKS, 'stem')}")
            return
        if self.fs is None:
            self.fs = 48000
        t = VTrack(path, "sample")
        t.offset_ms = round(at * 1000)
        self.tracks.append(t)
        self._push_undo(("track_add", t, None))
        self._rebuild()
        self._render(t)
        self._update()

    def _preset_ready(self, fut, at, kind):
        try:
            path = fut.result()
        except Exception as e:  # noqa: BLE001
            self.win.toast(str(e))
            return False
        if len(self.tracks) >= MAX_TRACKS:
            self.win.toast(f"Max {count(MAX_TRACKS, 'stem')}")
            return False
        if self.fs is None:
            self.fs = 48000
        t = VTrack(path, "sample")
        t.offset_ms = round(at * 1000)
        self.tracks.append(t)
        self._push_undo(("track_add", t, None))
        self._rebuild()
        self._render(t)
        self._update()
        self.win.toast(tr("sc_preset_added", name=tr("sc_src_" + kind), at=C.fmt_dur(at)))
        return False

    def _edit(self, t, op):
        self._edit_many([(t, op)])

    def _edit_many(self, edits):
        """Edycje kilku ścieżek naraz – jeden wpis do cofania (Ctrl+Z cofa cały blok)."""
        tracks = []
        for t, op in edits:
            t.ops.append(op)
            tracks.append(t)
            L.log(f"{os.path.basename(t.path)}: edycja {op[0]}", tag="edit")
        self._push_undo(("ops", tuple(tracks), None))
        for t in dict.fromkeys(tracks):
            self._post(t)

    # ---------------------------------------------------------------- 1.2.0 vocal effects (ops "fx", by stable id)
    def fx_list(self, t):
        """Effects of a track / clip in list order: [op] (copies)."""
        return [list(op) for op in t.ops if VFX.is_fx(op)]

    def _fx_set(self, t, fx_id, op, idx):
        """Put `op` (None = remove) for fx_id at position idx (None = where it is / end). -> (previous op, index)."""
        i = VFX.find(t.ops, fx_id)
        prev = (list(t.ops[i]), i) if i >= 0 else (None, None)
        if i >= 0:
            t.ops.pop(i)
        if op is not None:
            pos = idx if idx is not None else (i if i >= 0 else len(t.ops))
            t.ops.insert(min(max(0, pos), len(t.ops)), list(op))
        return prev

    def fx_add(self, t, kind, params=None, a=None, b=None, undo=True):
        """Effect on a vocal track / clip: range [a, b) in its own time; a = b = None -> whole vocal. -> fx_id."""
        if t is self.backing or t not in self._all():
            return None
        op = VFX.make_op(kind, a or 0.0, b, params)
        self._fx_set(t, op[5], op, None)
        if undo:
            self._push_undo(("vfx", t, (op[5], None, None)))
        L.log(f"{os.path.basename(t.path)}: efekt {kind} ({op[5]})", tag="edit")
        self._post(t)
        return op[5]

    def fx_apply_selection(self, kind, params=None):
        """Effect on the timeline selection (every selected vocal track / clip) – one Undo step. -> [fx_id]."""
        items, _span = self._sel_tracks()
        items = [it for it in items if it[0] is not self.backing]
        ids, entries = [], []
        for t, a, b in items:
            if b - a < 0.01:
                continue
            fid = self.fx_add(t, kind, params, a, b, undo=False)
            if fid:
                ids.append(fid)
                entries.append(("vfx", t, (fid, None, None)))
        if entries:
            self._push_undo(("batch", tuple(entries), None) if len(entries) > 1 else entries[0])
        return ids

    def fx_edit(self, t, fx_id, params=None, a=None, b=None):
        """New parameters (merged) and/or range for an existing effect – same id, same place in the list."""
        i = VFX.find(t.ops, fx_id)
        if i < 0:
            return False
        cur = t.ops[i]
        na = cur[1] if a is None else a
        nb = cur[2] if b is None else (None if b == "end" else b)
        op = VFX.make_op(cur[3], na, nb, {**cur[4], **(params or {})}, fx_id)
        if op == cur:
            return False
        prev = self._fx_set(t, fx_id, op, i)
        self._push_undo(("vfx", t, (fx_id,) + prev))
        self._post(t)
        return True

    def fx_remove(self, t, fx_id):
        prev = self._fx_set(t, fx_id, None, None)
        if prev[0] is None:
            return False
        self._push_undo(("vfx", t, (fx_id,) + prev))
        self._post(t)
        return True

    def fx_dialog(self, kind=None, edit=None):
        """Efekty → Efekty wokalne / menu osi czasu: okno parametrów efektu (nowy albo edycja istniejącego)."""
        if self.busy:
            return None
        from .vfx_dialog import open_dialog
        return open_dialog(self, kind, edit)

    def _tl_refresh(self):
        lanes = []
        b = self.backing
        if b:
            lanes.append(Lane(b, tr("bk_short"), "backing"))
        clips = []
        for n, t in enumerate(self.tracks):
            row = Lane(t, f"{LETTERS[n]} · {os.path.splitext(os.path.basename(t.path))[0]}", "vocal")
            lanes.append(row)
            clips += [Lane(c, row.name, "vocal", parent=row) for c in t.clips]
        self.timeline.set_lanes(lanes, clips)
        self.tl_group.set_visible(bool(lanes))

    def _tl_peaks(self, obj, path):
        fut = self.ex.submit(V.peaks, path)

        def done(f):
            try:
                pk, dur = f.result()
            except Exception:  # noqa: BLE001
                return False
            self.timeline.set_peaks(obj, pk, dur)
            return False
        fut.add_done_callback(lambda f: GLib.idle_add(done, f))

    def _flush_pending(self):
        """Zmiany suwaków czekające 600 ms -> do historii teraz (zanim trafi tam coś nowszego)."""
        for key, (o, old, src) in list(self._pend.items()):
            GLib.source_remove(src)
            self._pend.pop(key)
            cur = {"volume": "volume_db", "fx": "fx", "offset": "offset_ms"}[key[0]]
            if getattr(o, cur) != old:
                self._undo.append((key[0], o, old))
                self._redo.clear()

    _VAL_ATTR = {"offset": "offset_ms", "volume": "volume_db", "fx": "fx", "mute": "mute", "solo": "solo", "smart_cut": "smart_cut",
                 "smart_off": "smart_off", "repair": "repaired"}

    def _revert(self, entry):
        """Restore the state stored in a history entry. Returns (entry that restores the state from before this call,
        toast key) or None when the target no longer exists. Every inverse stores the exact objects/values that were
        replaced (no recomputation), so undo -> redo -> undo walks between identical states."""
        kind, obj, old = entry
        if kind == "batch":                                             # several changes at once -> all of them
            inv, keys = [], set()
            for e in reversed(obj):
                r = self._revert(e)
                if r is not None:
                    inv.append(r[0])
                    keys.add(r[1])
            key = keys.pop() if len(keys) == 1 else "ops"
            return (("batch", tuple(reversed(inv)), None), key) if inv else None
        if kind == "offsets":                                           # whole group moved
            live = [(o, prev) for o, prev in obj if o is self.backing or o in self._all()]
            if not live:
                return None
            inv = tuple((o, o.offset_ms) for o, _p in live)
            for o, prev in live:
                self._tl_offset(o, prev)
            self.timeline.selection = None
            return ("offsets", inv, None), "offset"
        if kind == "ops":                                               # drop the last edit op (kept for redo)
            tracks = [t for t in (obj if isinstance(obj, tuple) else (obj,))
                      if (t in self._all() or t is self.backing) and t.ops]
            if not tracks:
                return None
            popped = [(t, t.ops.pop()) for t in tracks]
            for t in dict.fromkeys(tracks):
                self._post(t)
            L.log(f"edycja cofnięta/ponowiona ({len(tracks)} {plural(len(tracks), 'stem', 'pl')})", tag="edit")
            return ("ops_add", tuple(popped), None), "ops"
        if kind == "ops_add":                                           # redo: put the same op objects back
            live = [(t, op) for t, op in obj if t in self._all() or t is self.backing]
            if not live:
                return None
            for t, op in live:
                t.ops.append(op)
            for t in dict.fromkeys(t for t, _op in live):
                self._post(t)
            return ("ops", tuple(t for t, _op in live), None), "ops"
        if kind == "track_add":                                         # remove the added track
            if obj not in self.tracks:
                return None
            idx = self.tracks.index(obj)
            self.remove(obj, undo=False)
            return ("track_del", obj, idx), "track_add"
        if kind == "track_del":                                         # bring the deleted track back
            if obj in self.tracks:
                return None
            self.tracks.insert(min(old, len(self.tracks)), obj)
            self._rebuild()
            self._remix()
            self._update()
            return ("track_add", obj, None), "track_del"
        if kind == "clip_add":                                          # remove pasted clips
            live = tuple(c for c in obj if c in c.parent.clips)
            if not live:
                return None
            for c in live:
                c.parent.clips.remove(c)
            self._clips_changed()
            return ("clip_del", live, None), "ops"
        if kind == "clip_del":                                          # bring deleted clips back
            live = tuple(c for c in obj if c.parent in self.tracks and c not in c.parent.clips)
            if not live:
                return None
            for c in live:
                c.parent.clips.append(c)
            self._clips_changed()
            return ("clip_add", live, None), "ops"
        if kind == "preset":                                            # preset of a track (+ its effect amount)
            if obj not in self.tracks or "dd" not in obj.w:
                return None
            cur = (obj.preset, obj.fx)
            key, fx = old
            self._quiet += 1
            try:
                obj.w["dd"].set_selected(V.TRACK_ORDER.index(key))     # -> _on_track_preset (render), no new entry
                if obj.fx != fx:
                    obj.fx = fx
                    obj.w["fx"].set_value(fx)
            finally:
                self._quiet -= 1
            L.log(f"{os.path.basename(obj.path)}: cofnięto/ponowiono (preset -> {key})", tag="edit")
            return ("preset", obj, cur), "preset"
        if kind == "vfx":                                               # effect added / edited / removed (1.2.0)
            if obj not in self._all():
                return None
            fx_id, op, idx = old
            prev = self._fx_set(obj, fx_id, op, idx)
            self._post(obj)
            return ("vfx", obj, (fx_id,) + prev), "vfx"
        if kind == "role":                                              # user role of a track (1.1.0)
            if obj not in self.tracks:
                return None
            cur = obj.role
            obj.role = dict(old) if old else None
            self._role_sync(obj)
            L.log(f"{os.path.basename(obj.path)}: cofnięto/ponowiono (rola -> {(old or {}).get('role', '–')})", tag="edit")
            return ("role", obj, dict(cur) if cur else None), "role"
        if kind not in self._VAL_ATTR or (obj is not self.backing and obj not in self._all()):
            return None                                                 # track removed – skip
        cur = getattr(obj, self._VAL_ATTR[kind])
        if kind == "offset":
            self._tl_offset(obj, old)
        elif kind in ("smart_off", "repair"):
            setattr(obj, self._VAL_ATTR[kind], old)
            for o in [obj] + obj.clips:
                self._render(o)
        elif kind == "volume":
            self._tl_volume(obj, old)
        elif kind == "fx":
            self._quiet += 1
            obj.w["fx"].set_value(old)
            self._quiet -= 1
        elif kind == "smart_cut":
            obj.smart_cut = old
        elif kind == "mute":
            self._tl_mute(obj, old)
        elif kind == "solo":
            self._tl_solo(obj, old)
        L.log(f"{os.path.basename(obj.path)}: cofnięto/ponowiono ({kind})", tag="edit")
        return (kind, obj, cur), kind

    def _push_undo(self, entry):
        self._flush_pending()
        self._undo.append(entry)
        self._redo.clear()                 # a new change after undo ends the redo branch

    def _note(self, kind, obj, old):
        """Zmiana suwakiem na karcie -> do cofania (Ctrl+Z). Przeciąganie suwaka to jedna zmiana:
        zapis 600 ms po ostatnim ruchu, z wartością sprzed pierwszego ruchu."""
        if self._quiet:
            return
        key = (kind, id(obj))
        o, first, src = self._pend.get(key, (obj, old, 0))
        if src:
            GLib.source_remove(src)

        def commit():
            self._pend.pop(key, None)
            cur = {"volume": "volume_db", "fx": "fx", "offset": "offset_ms"}[kind]
            if getattr(obj, cur) != first:
                self._undo.append((kind, obj, first))
                self._redo.clear()
            return False
        self._pend[key] = (obj, first, GLib.timeout_add(600, commit))

    def _tl_volume(self, obj, db):
        """Pokrętło na osi czasu -> ten sam suwak „Głośność” (on zmienia mikser na żywo)."""
        self._quiet += 1
        try:
            if obj is self.backing:
                self.bk_vol.set_value(db)
            elif obj in self.tracks and obj.w:
                obj.w["vol"].set_value(db)
        finally:
            self._quiet -= 1

    def _tl_mute(self, obj, on):
        """Przycisk M na osi czasu -> ten sam przycisk wyciszenia co na karcie ścieżki / podkładu."""
        if obj is self.backing:
            self.bk_mute.set_active(on)
        elif obj in self.tracks and obj.w:
            obj.w["mute"].set_active(on)

    def _tl_solo(self, obj, on):
        """Przycisk S na osi czasu: odsłuch tylko ścieżek z włączonym solo (scalony plik się nie zmienia)."""
        obj.solo = on
        n = sum(1 for o in self.tracks + ([self.backing] if self.backing else []) if o.solo)
        L.log(f"solo: {n} {plural(n, 'stem', 'pl')}" if n else "solo wyłączone", tag="ui")
        self.mixer.update_volumes()
        self.timeline.queue_draw()

    def _tl_offset(self, obj, ms):
        """Klip przeciągnięty na osi czasu -> to samo pole co suwak „Przesunięcie” (ono przelicza dźwięk)."""
        self._quiet += 1
        try:
            if obj is self.backing:
                self.bk_of_spin.set_value(ms)
            elif obj in self.tracks and obj.w:
                obj.w["of_spin"].set_value(ms)
            elif isinstance(obj, Clip):                           # klip: bez pola na karcie – od razu przelicz
                obj.offset_ms = ms
                self._post(obj)
                self.timeline.queue_draw()
        finally:
            self._quiet -= 1

    # ---------------------------------------------------------------- podkład
    def _backing_group(self):
        g = Adw.PreferencesGroup(title=tr("bk_title"), description=tr("bk_sub"))
        self.bk_row = Adw.ActionRow(title=tr("bk_none"), activatable=True)
        self.bk_row.add_prefix(Gtk.Image(icon_name="audio-x-generic-symbolic"))
        self.bk_spin = Gtk.Spinner(valign=Gtk.Align.CENTER, visible=False)
        self.bk_mute = Gtk.ToggleButton(icon_name="audio-volume-muted-symbolic", tooltip_text=tr("mute"),
                                        valign=Gtk.Align.CENTER, visible=False)
        self.bk_mute.add_css_class("flat")
        self.bk_mute.connect("toggled", self._on_bk_mute)
        self.bk_rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("remove"), valign=Gtk.Align.CENTER,
                                visible=False)
        self.bk_rm.add_css_class("flat")
        self.bk_rm.connect("clicked", lambda *_: self.set_backing(None))
        self.bk_pick = Gtk.Button(label=tr("bk_choose"), valign=Gtk.Align.CENTER)
        self.bk_pick.connect("clicked", lambda *_: self.choose_backing())
        for w in (self.bk_spin, self.bk_mute, self.bk_rm, self.bk_pick):
            self.bk_row.add_suffix(w)
        self.bk_row.connect("activated", lambda *_: self.choose_backing())
        g.add(self.bk_row)
        self.bk_vol_row = Adw.ActionRow(title=tr("volume"), visible=False)
        self.bk_vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -30, 12, 0.5)
        self.bk_vol.set_hexpand(True)
        self.bk_vol.set_draw_value(False)
        self.bk_vol.set_size_request(220, -1)
        self.bk_vol.add_mark(0, Gtk.PositionType.BOTTOM, None)
        self.bk_vol.connect("value-changed", self._on_bk_volume)
        self.bk_vol_v = Gtk.Label(label=f"{num(0.0, '+.1f')} dB", width_chars=8, xalign=1)
        self.bk_vol_v.add_css_class("numeric")
        self.bk_vol_row.add_suffix(self.bk_vol)
        self.bk_vol_row.add_suffix(self.bk_vol_v)
        g.add(self.bk_vol_row)
        self.bk_of_row = Adw.ActionRow(title=tr("offset"), subtitle=tr("offset_tip"), visible=False)
        self.bk_of = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -30000, 30000, 1)
        self.bk_of.set_round_digits(0)
        self.bk_of.set_hexpand(True)
        self.bk_of.set_draw_value(False)
        self.bk_of.set_size_request(220, -1)
        self.bk_of.add_mark(0, Gtk.PositionType.BOTTOM, None)
        self.bk_of_spin = Gtk.SpinButton.new_with_range(-600000, 600000, 1)
        self.bk_of_spin.set_valign(Gtk.Align.CENTER)
        self.bk_of_spin.set_width_chars(5)
        self.bk_of.connect("value-changed", lambda sc: abs(self.bk_of_spin.get_value()) < 30000
                           and self.bk_of_spin.get_value() != round(sc.get_value()) and self.bk_of_spin.set_value(round(sc.get_value())))
        self.bk_of_spin.connect("value-changed", self._on_bk_offset)
        ms = Gtk.Label(label="ms")
        ms.add_css_class("caption")
        for w in (self.bk_of, self.bk_of_spin, ms):
            self.bk_of_row.add_suffix(w)
        g.add(self.bk_of_row)
        return g

    def choose_backing(self):
        if self.busy:
            return
        C.open_audio_dialog(self.win, lambda paths: paths and self.set_backing(paths[0]))

    def _on_bk_offset(self, sp):
        b = self.backing
        if not b:
            return
        self._note("offset", b, b.offset_ms)
        b.offset_ms = round(sp.get_value())
        if round(self.bk_of.get_value()) != b.offset_ms:
            self.bk_of.set_value(b.offset_ms)
        self.timeline.queue_draw()
        src = self._offset_src.pop("bk", 0)
        if src:
            GLib.source_remove(src)

        def go():
            self._offset_src.pop("bk", None)
            self._bk_shift()
            return False
        self._offset_src["bk"] = GLib.timeout_add(450, go)

    def _bk_shift(self):
        b = self.backing
        if not b or not b.raw:
            return
        b.shift_token += 1
        tok = b.shift_token
        if abs(b.offset_ms) < 0.5 and not b.ops:
            b.dry = b.raw
            self._tl_peaks(b, b.raw)
            self._remix()
            return
        fut = self.ex.submit(V.prepare_backing_edit, b.raw, [list(o) for o in b.ops], b.offset_ms)

        def done(f):
            if b is self.backing and tok == b.shift_token:
                try:
                    b.dry, pk, dur = f.result()
                    self.timeline.set_peaks(b, pk, dur)
                except Exception as e:  # noqa: BLE001
                    b.error = str(e)
                self._bk_fill()
                self._remix()
            return False
        fut.add_done_callback(lambda f: GLib.idle_add(done, f))

    def set_backing(self, path, volume_db=0.0, mute=False, in_mix=False, offset_ms=0.0):
        if self.busy:
            return
        self.backing = Backing(path) if path else None
        if self.backing:
            b = self.backing
            b.volume_db, b.mute, b.in_mix, b.offset_ms = volume_db, mute, in_mix, offset_ms
            L.log(f"podkład: {os.path.basename(path)}", tag="ui")
            if self.fs is None:
                try:
                    self.fs = sf.info(path).samplerate
                except Exception:  # noqa: BLE001
                    self.fs = 48000
            fut = self.ex.submit(V.prepare_backing, path, self.fs)
            fut.add_done_callback(lambda f, b=b: GLib.idle_add(self._backing_ready, b, f))
        elif not self.tracks:
            self.fs = None
        self._bk_fill()
        self._tl_refresh()
        self._remix()

    def _backing_ready(self, b, fut):
        if b is not self.backing:
            return False
        try:
            b.raw, b.duration = fut.result()
        except Exception as e:  # noqa: BLE001
            b.error = str(e)
            self._bk_fill()
            return False
        self._bk_fill()
        self._tl_peaks(b, b.raw)
        self._bk_shift()
        return False

    def _bk_fill(self):
        b = self.backing
        has = b is not None
        for w in (self.bk_mute, self.bk_rm, self.bk_vol_row, self.bk_of_row):
            w.set_visible(has)
        self.bk_pick.set_label(tr("bk_change") if has else tr("bk_choose"))
        busy = has and b.raw is None and not b.error
        self.bk_spin.set_visible(busy)
        self.bk_spin.set_spinning(busy)
        if not has:
            self.bk_row.set_title(tr("bk_none"))
            self.bk_row.set_subtitle("")
            return
        self.bk_row.set_title(C.esc(os.path.basename(b.path)))
        if b.error:
            self.bk_row.set_subtitle(f"⚠ {tr('analysis_failed')}: {C.esc(b.error[:70])}")
        elif busy:
            self.bk_row.set_subtitle(tr("rendering"))
        else:
            self.bk_row.set_subtitle(tr("bk_meta", dur=C.fmt_dur(b.duration)))
        self.bk_vol.set_value(b.volume_db)
        self.bk_of_spin.set_value(b.offset_ms)
        self.bk_mute.set_active(b.mute)
        self.bk_vol_v.set_text(f"{num(b.volume_db, '+.1f')} dB")

    def _on_bk_volume(self, sc):
        if self.backing:
            self._note("volume", self.backing, self.backing.volume_db)
            self.backing.volume_db = round(sc.get_value() * 2) / 2
            self.bk_vol_v.set_text(f"{num(self.backing.volume_db, '+.1f')} dB")
            self.mixer.update_volumes()
            self.timeline.queue_draw()

    def _on_bk_mute(self, btn):
        if self.backing:
            self.backing.mute = btn.get_active()
            self.timeline.queue_draw()
            self.mixer.update_volumes()
            self._update()

    def _on_bk_mix(self, row, _p):
        if self.backing:
            self.backing.in_mix = row.get_active()
            self._update()

    def _player_bar(self):
        lg = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        for m in ("top", "bottom", "start", "end"):
            getattr(lg, f"set_margin_{m}")(8 if m in ("top", "bottom") else 18)
        row = Gtk.Box(spacing=10)
        # transport jak w Audacity: prostokątne przyciski ⏮ ▶ ■ ⏭ 🔁
        tr_box = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        tr_box.add_css_class("transport")

        def tbtn(icon, tip, cb, cls=None):
            b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER)
            b.add_css_class("transport-btn")
            if cls:
                b.add_css_class(cls)
            b.connect("clicked", lambda *_: cb())
            tr_box.append(b)
            return b
        tbtn("media-skip-backward-symbolic", tr("to_start") + " (Home)", self.to_start)
        self.play_btn = tbtn("media-playback-start-symbolic", tr("play") + " (Space)", self.play_toggle, "transport-play")
        tbtn("media-playback-stop-symbolic", tr("stop_tip"), self.stop_play)
        tbtn("media-skip-forward-symbolic", tr("to_end") + " (End)", self.to_end)
        self.loop_btn = Gtk.ToggleButton(icon_name="media-playlist-repeat-symbolic", tooltip_text=tr("loop_tip"),
                                         valign=Gtk.Align.CENTER)
        self.loop_btn.add_css_class("transport-btn")
        self.loop_btn.connect("toggled", lambda b: setattr(self.mixer, "loop", b.get_active()))
        tr_box.append(self.loop_btn)
        self.pos = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.1)
        self.pos.set_hexpand(True)
        self.pos.set_draw_value(False)
        self._pos_h = self.pos.connect("change-value", lambda _s, _c, v: (self.mixer.seek(v), False)[1])
        self.time_lbl = Gtk.Label(label="0:00 / 0:00")
        self.time_lbl.add_css_class("numeric")
        row.append(tr_box)
        row.append(self.pos)
        row.append(self.time_lbl)
        lg.append(row)
        mrow = Gtk.Box(spacing=10)
        mrow.set_margin_top(8)
        self.meter = Gtk.LevelBar(min_value=0, max_value=1, hexpand=True, valign=Gtk.Align.CENTER)
        self.meter.add_css_class("peak-meter")
        self.meter.add_offset_value("hot", 0.95)
        self.meter_lbl = Gtk.Label(label="", xalign=0, ellipsize=Pango.EllipsizeMode.END, width_chars=10)
        self.meter_lbl.add_css_class("caption")
        mrow.append(self.meter)
        self.meter_db = Gtk.Label(label="−∞ dB", width_chars=8)
        self.meter_db.add_css_class("numeric")
        mrow.append(self.meter_db)
        lg.append(mrow)
        self.meter_msg = Gtk.Label(xalign=0, wrap=True)
        self.meter_msg.add_css_class("caption")
        self.meter_msg.set_margin_top(4)
        lg.append(self.meter_msg)
        return lg

    def _track_row(self, n, t):
        row = Gtk.Box()
        row.add_css_class("card")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for m in ("top", "bottom"):
            getattr(outer, f"set_margin_{m}")(10)
        outer.set_margin_start(12)
        outer.set_margin_end(8)

        top = Gtk.Box(spacing=10)
        badge = Gtk.Label(label=LETTERS[n])
        badge.add_css_class("track-badge")
        badge.set_valign(Gtk.Align.CENTER)
        names = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        title = Gtk.Label(label=os.path.basename(t.path), xalign=0, wrap=True, lines=2,
                          wrap_mode=Pango.WrapMode.WORD_CHAR, ellipsize=Pango.EllipsizeMode.END)
        title.add_css_class("heading")
        sub = Gtk.Label(xalign=0)
        sub.add_css_class("dim-label")
        sub.add_css_class("caption")
        names.append(title)
        names.append(sub)
        spin = Gtk.Spinner(valign=Gtk.Align.CENTER)
        dd = Gtk.DropDown.new_from_strings([tr("vp_" + k) for k in V.TRACK_ORDER])
        dd.set_selected(V.TRACK_ORDER.index(t.preset))
        dd.set_valign(Gtk.Align.CENTER)
        dd.connect("notify::selected", self._on_track_preset, t)
        role_dd = Gtk.DropDown.new_from_strings([tr("role_" + k) for k in ROLE_UI])
        role_dd.set_selected(ROLE_UI.index(t.role["role"]) if t.role else 0)
        role_dd.set_valign(Gtk.Align.CENTER)
        role_dd.connect("notify::selected", self._on_card_role, t)
        role_dd.set_tooltip_text(tr("role_tip") + "\n" + self._role_state_text(t))
        _role_css()
        _role_dd_class(role_dd, t.role["role"] if t.role else "AUTO")
        role_warn = Gtk.Button(icon_name="dialog-warning-symbolic", tooltip_text=tr("role_confirm"),
                               valign=Gtk.Align.CENTER, visible=bool(t.role and t.role.get("state") != RS.OK))
        role_warn.add_css_class("flat")
        role_warn.add_css_class("warning")
        role_warn.connect("clicked", lambda *_: self._role_confirm(t))
        mute = Gtk.ToggleButton(icon_name="audio-volume-muted-symbolic", tooltip_text=tr("mute"),
                                active=t.mute, valign=Gtk.Align.CENTER)
        mute.add_css_class("flat")
        mute.connect("toggled", self._on_mute, t)
        lock = Gtk.ToggleButton(icon_name="changes-prevent-symbolic", tooltip_text=tr("bal_lock_tip"),
                                active=bool(getattr(t, "vol_lock", False)), valign=Gtk.Align.CENTER)
        lock.add_css_class("flat")
        lock.connect("toggled", lambda b, t=t: setattr(t, "vol_lock", b.get_active()))
        rm = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("remove"), valign=Gtk.Align.CENTER)
        rm.add_css_class("flat")
        rm.connect("clicked", lambda *_: self.remove(t))
        auto_lb = Gtk.Label(label="✓ SMART AUTO", valign=Gtk.Align.CENTER, visible=self._auto_applied(t),
                            tooltip_text=tr("auto_s_applied_tip"))
        auto_lb.add_css_class("caption")
        auto_lb.add_css_class("success")
        for w in (badge, names, spin, auto_lb, dd, role_dd, role_warn, mute, lock, rm):
            top.append(w)
        outer.append(top)

        sl = Gtk.Grid(column_spacing=10, row_spacing=2)
        sl.set_margin_start(38)
        vol_l = Gtk.Label(label=tr("volume"), xalign=0)
        vol_l.add_css_class("caption")
        vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -24, 12, 0.5)
        vol.set_value(t.volume_db)
        vol.set_hexpand(True)
        vol.set_draw_value(False)
        vol.add_mark(0, Gtk.PositionType.BOTTOM, None)
        vol_v = Gtk.Label(width_chars=8, xalign=1)
        vol_v.add_css_class("numeric")
        vol_v.add_css_class("caption")
        vol.connect("value-changed", self._on_volume, t)
        fx_l = Gtk.Label(label=tr("fx"), xalign=0)
        fx_l.add_css_class("caption")
        fx = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        fx.set_value(t.fx)
        fx.set_hexpand(True)
        fx.set_draw_value(False)
        fx_v = Gtk.Label(width_chars=8, xalign=1)
        fx_v.add_css_class("numeric")
        fx_v.add_css_class("caption")
        fx.connect("value-changed", self._on_fx, t)
        sl.attach(vol_l, 0, 0, 1, 1)
        sl.attach(vol, 1, 0, 1, 1)
        sl.attach(vol_v, 2, 0, 1, 1)
        sl.attach(fx_l, 0, 1, 1, 1)
        sl.attach(fx, 1, 1, 1, 1)
        sl.attach(fx_v, 2, 1, 1, 1)
        of_l = Gtk.Label(label=tr("offset"), xalign=0, tooltip_text=tr("offset_tip"))
        of_l.add_css_class("caption")
        of = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -30000, 30000, 1)
        of.set_round_digits(0)
        of.set_value(t.offset_ms)
        of.set_hexpand(True)
        of.set_draw_value(False)
        of.add_mark(0, Gtk.PositionType.BOTTOM, None)
        of.set_tooltip_text(tr("offset_tip"))
        of_v = Gtk.Box(spacing=2, halign=Gtk.Align.END)
        of_spin = Gtk.SpinButton.new_with_range(-600000, 600000, 1)
        of_spin.set_value(t.offset_ms)
        of_spin.set_width_chars(5)
        of_spin.add_css_class("caption")
        of_ms = Gtk.Label(label="ms")
        of_ms.add_css_class("caption")
        of_v.append(of_spin)
        of_v.append(of_ms)
        of.connect("value-changed", lambda sc: abs(of_spin.get_value()) < 30000
                   and of_spin.get_value() != round(sc.get_value()) and of_spin.set_value(round(sc.get_value())))
        of_spin.connect("value-changed", self._on_offset, t)
        sl.attach(of_l, 0, 2, 1, 1)
        sl.attach(of, 1, 2, 1, 1)
        sl.attach(of_v, 2, 2, 1, 1)
        outer.append(sl)
        outer.set_hexpand(True)
        row.append(outer)
        t.w = dict(role_dd=role_dd, role_warn=role_warn, auto_lb=auto_lb, sub=sub, spin=spin, dd=dd, vol=vol, vol_v=vol_v, fx=fx, fx_v=fx_v, mute=mute, of=of,
                   of_spin=of_spin)
        self._label_values(t)
        self._fill_sub(t)
        return row

    # ================================================================ pliki
    def choose_files(self):
        C.open_audio_dialog(self.win, self.add_files)

    def add_files(self, paths):
        if self.busy or not paths:
            return
        known = {t.path for t in self.tracks}
        paths = sorted([p for p in paths if p not in known], key=lambda p: os.path.basename(p).lower())
        room = MAX_TRACKS - len(self.tracks)
        if len(paths) > room:
            self.win.toast(f"Max {count(MAX_TRACKS, 'stem')}")
            paths = paths[:room]
        if not paths:
            return
        if self.fs is None:
            try:
                self.fs = sf.info(paths[0]).samplerate
            except Exception:  # noqa: BLE001
                self.fs = 48000
        # 0.29: new files start WITHOUT a preset (no DSP) unless a tile was chosen this session
        new = [VTrack(p, self.album_preset if getattr(self, "_tile_chosen", False) else "raw") for p in paths]
        got = self._adopt_orphan_roles(new)
        for p in paths:
            L.log(f"dodano ścieżkę {os.path.basename(p)}", tag="ui")
        self.tracks = sorted(self.tracks + new, key=lambda t: os.path.basename(t.path).lower())
        self._rebuild()
        for t in new:
            if getattr(t, "_restore_repair", False):
                self._restore_repaired(t)
            else:
                self._render(t)
        self._update()

    def remove(self, t, undo=True):
        if self.busy:
            return
        if undo:
            self._push_undo(("track_del", t, self.tracks.index(t)))
        self.tracks.remove(t)
        if not self.tracks and not self.backing:
            self.fs = None
        self._rebuild()
        self._remix()
        self._update()

    # ---------------------------------------------------------------- 1.1.0: pamięć ról wokali (API dla etapów 4–5)
    def relink(self, paths):
        """Missing-files dialog -> 'Locate files…': chosen files are added; one with the same content as a missing
        track takes its track id, role and settings back. -> (recovered, chosen)."""
        self._last_adopted = 0
        self.add_files(list(paths))
        return getattr(self, "_last_adopted", 0), len(paths)

    def _adopt_orphan_roles(self, new):
        """New tracks: a file with the SAME content as a remembered role of a missing track (moved / renamed on disk)
        takes that role and track id back. Content hash only – never name, position or duration."""
        orphans = getattr(self, "role_orphans", [])
        used = {t.track_id for t in self.tracks}
        got = 0
        for t in new:
            i = RS.match_orphan(orphans, t.path)
            if i is None:
                continue
            o = orphans.pop(i)
            if o["track_id"] not in used:
                t.track_id = o["track_id"]
            used.add(t.track_id)
            t.role = RS.verify(dict(o["role"]), t.path)
            e = o.get("entry")
            if e:                                    # the same track: its preset and settings come back too
                if e.get("preset") in V.TRACK_ORDER:
                    t.preset = e["preset"]
                self._track_settings(t, e)
            got += 1
            L.log(f"{os.path.basename(t.path)}: rola {o['role']['role']} odzyskana (ten sam plik, inne miejsce)", tag="project")
        self._last_adopted = got
        return got

    # ---------------------------------------------------------------- 1.1.0 etap 4: wybór roli przy ścieżce
    def _role_label(self, t):
        """Pigułka roli na torze -> (tekst, styl). Rola użytkownika pełna, Auto przerywaną linią, ⚠ = do potwierdzenia."""
        r = t.role
        if r:
            warn = r.get("state") != RS.OK
            return (("⚠ " if warn else "") + tr("role_" + r["role"]), "warn" if warn else "user",
                    ROLE_WARN_RGB if warn else ROLE_RGB[r["role"]])
        h = getattr(self, "_role_hints", {}).get(t.track_id)
        return (tr("role_pill_auto_s", r=tr("role_" + h)) if h else tr("role_pill_auto")), "auto", ROLE_RGB["AUTO"]

    def _role_state_text(self, t):
        r = t.role
        if not r:
            h = getattr(self, "_role_hints", {}).get(t.track_id)
            return tr("role_st_auto_s", r=tr("role_" + h)) if h else tr("role_st_auto")
        return tr({RS.OK: "role_st_user", RS.CHANGED: "role_st_changed"}.get(r.get("state"), "role_st_unverified"))

    def _role_sync(self, t=None):
        """Widok po zmianie roli (wybór, Undo/Redo, potwierdzenie): lista na karcie, ⚠, pigułka na torze."""
        for o in ([t] if t is not None else list(self.tracks)):
            w = getattr(o, "w", {}) or {}
            dd = w.get("role_dd")
            if dd is not None:
                idx = ROLE_UI.index(o.role["role"]) if o.role else 0
                if dd.get_selected() != idx:
                    self._role_quiet = True
                    try:
                        dd.set_selected(idx)
                    finally:
                        self._role_quiet = False
                dd.set_tooltip_text(tr("role_tip") + "\n" + self._role_state_text(o))
                _role_dd_class(dd, o.role["role"] if o.role else "AUTO")
            if w.get("role_warn") is not None:
                w["role_warn"].set_visible(bool(o.role and o.role.get("state") != RS.OK))
        self.timeline.queue_draw()

    def _role_pick(self, t, key):
        if t not in self.tracks:            # a role is metadata only – allowed while rendering / playing
            return
        role = None if key == "AUTO" else key
        if role is None and t.role is None:
            return
        self.set_role(t, role)
        self._role_sync(t)
        self.win.toast(tr("role_cleared") if role is None else tr("role_set", r=tr("role_" + role)))

    def _role_confirm(self, t):
        """changed / unverified -> the user accepts the CURRENT audio for this role (new fingerprint, one Undo step)."""
        if not t.role or t.role.get("state") == RS.OK:
            return
        self.set_role(t, t.role["role"])
        self._role_sync(t)
        self.win.toast(tr("role_confirmed", r=tr("role_" + t.role["role"])))

    def _on_card_role(self, dd, _p, t):
        if getattr(self, "_role_quiet", False):
            return
        self._role_pick(t, ROLE_UI[dd.get_selected()])

    def _tl_role(self, t, rect):
        """Pigułka roli przy torze: stan + lista ról (+ Potwierdź), jak lista presetów."""
        pop = Gtk.Popover(has_arrow=True, position=Gtk.PositionType.RIGHT)   # opens beside the pill, never off-screen
        pop.set_parent(self.timeline)
        rx, ry, rw, rh = rect
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(rx), int(ry), int(rw), int(rh)
        pop.set_pointing_to(r)
        _preset_pop_css()
        pop.add_css_class("pma-preset-pop")
        keep = self._keep_scroll()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        st = Gtk.Label(label=self._role_state_text(t), wrap=True, max_width_chars=32, xalign=0)
        st.add_css_class("dim-label")
        st.set_margin_start(8)
        st.set_margin_end(8)
        box.append(st)
        cur = t.role["role"] if t.role else "AUTO"
        if t.role and t.role.get("state") != RS.OK:
            cb = Gtk.Button(label=tr("role_confirm"))
            cb.add_css_class("suggested-action")
            cb.connect("clicked", lambda *_: (pop.popdown(), self._role_confirm(t)))
            box.append(cb)
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        for k in ROLE_UI:
            row = Gtk.Box(spacing=6)
            ic = Gtk.Image.new_from_icon_name("object-select-symbolic") if k == cur else Gtk.Image()
            ic.set_pixel_size(12)
            row.append(ic)
            dot = Gtk.Label(label="●")
            dot.add_css_class("role-dot-" + k.lower())
            row.append(dot)
            row.append(Gtk.Label(label=tr("role_" + k), xalign=0, hexpand=True))
            lb.append(row)
        _role_css()

        def picked(_lb, rw_):
            pop.popdown()
            self._role_pick(t, ROLE_UI[rw_.get_index()])
        lb.connect("row-activated", picked)
        box.append(lb)
        pop.set_child(box)
        pop.connect("closed", lambda p: (keep(), GLib.idle_add(p.unparent), GLib.timeout_add(60, keep)))
        pop.connect("map", lambda p: (keep(), GLib.timeout_add(60, keep)))
        pop.popup()
        self._role_pop = pop

    def _keep_scroll(self):
        """Closing a popover returns focus to the timeline and GTK scrolls the page to it – put the view back."""
        adjs, w = [], self.timeline.get_parent()
        while w is not None:
            if isinstance(w, Gtk.Viewport) and w.get_scroll_to_focus():
                w.set_scroll_to_focus(False)        # a click on the timeline must never jump the page
            if isinstance(w, Gtk.ScrolledWindow):
                for a in (w.get_vadjustment(), w.get_hadjustment()):
                    adjs.append((a, a.get_value()))
            w = w.get_parent()

        def restore():
            for a, val in adjs:
                if abs(a.get_value() - val) > 0.5:
                    a.set_value(val)
            return False
        return restore

    def set_role_hints(self, bal):
        """SMART's last recognised roles (shown as 'Auto: …' only – never stored, never a user decision)."""
        if not bal or bal.get("error"):
            return
        from ..engine.intel.auto.balance import PUBLIC
        ids = {t.track_id for t in self.tracks}
        self._role_hints = {x["id"]: PUBLIC.get(x["role"], "UNCERTAIN") for x in bal.get("tracks", [])
                            if x.get("id") in ids and x.get("source") != "user"}
        self._role_sync()

    def role_of(self, t):
        """-> user role entry (dict: role, source, fp, state) or None. Never a SMART suggestion."""
        return dict(t.role) if t.role else None

    def set_roles(self, changes):
        """User decision: {track: role name or None (= remove)} -> one Undo step. Returns how many changed."""
        entries = []
        for t, role in changes.items():
            if t not in self.tracks:
                continue
            new = RS.make(role, t.path) if role else None
            if role and new is None:
                raise ValueError(f"unknown role {role!r}")
            if (t.role or {}).get("role") == (new or {}).get("role") and (t.role or {}).get("state") == RS.OK:
                continue
            entries.append(("role", t, dict(t.role) if t.role else None))
            t.role = new
            L.log(f"{os.path.basename(t.path)}: rola -> {role or '–'}", tag="edit")
        if entries:
            self._push_undo(entries[0] if len(entries) == 1 else ("batch", tuple(entries), None))
        return len(entries)

    def set_role(self, t, role):
        return self.set_roles({t: role})

    def manual_roles(self):
        """Confirmed + verified user roles for balance.plan: {track_id: role name}."""
        out = {}
        for t in self.tracks:
            r = RS.engine_role(t.role)
            if r:
                out[t.track_id] = r
        return out

    def clear(self):
        if self.busy:
            return
        self.handoff_slot = self.handoff_fp = None
        self.tracks = []
        self.role_orphans = []
        self.fs = None
        self.backing = None
        self._bk_fill()
        self.mixer.stop()
        self._rebuild()
        self._update()

    def _rebuild(self):
        self._manual_visible()
        self.list.remove_all()
        for n, t in enumerate(self.tracks):
            self.list.append(self._track_row(n, t))
        self._tl_refresh()

    def _fill_sub(self, t):
        if not t.w:
            return
        rendering = t.dry is None and not t.error
        t.w["spin"].set_spinning(rendering)
        t.w["spin"].set_visible(rendering)
        if t.error:
            t.w["sub"].set_text(f"⚠ {tr('analysis_failed')}: {t.error[:70]}")
        elif rendering:
            t.w["sub"].set_text(tr("vp_loading") if t.preset == "raw" or getattr(self, "_opening", False) else tr("vp_mastering"))
        else:
            off = f" · {num(t.offset_ms, '+.0f')} ms" if abs(t.offset_ms) >= 0.5 else ""
            t.w["sub"].set_text(f"{C.fmt_dur(t.duration)} · {tr('vp_' + t.preset)}{off}")

    def _label_values(self, t):
        t.w["vol_v"].set_text(f"{num(t.volume_db, '+.1f')} dB")
        t.w["fx_v"].set_text(f"{int(round(t.fx))}%")

    # ================================================================ render
    def _render(self, t):
        t.token += 1
        tok = t.token
        t.dry = t.wet = t.raw = None
        t.error = ""
        self._fill_sub(t)
        fut = self.ex.submit(V.render_track, self._src(t), t.preset, self.fs,
                             dict(t.manual or self.manual) if t.preset == "manual" else None,
                             not getattr(t.parent if isinstance(t, Clip) else t, "smart_off", False))
        fut.add_done_callback(lambda f: GLib.idle_add(self._rendered, t, tok, f))
        self._update()

    @staticmethod
    def _src(t):
        """Plik do obróbki: naprawiona kopia (Smart Repair) albo oryginał. Klip bierze kopię swojego toru."""
        if t.repaired:
            return t.repaired
        if isinstance(t, Clip) and t.path == t.parent.path and t.parent.repaired:
            return t.parent.repaired
        return t.path

    def _rendered(self, t, tok, fut):
        if tok != t.token or t not in self._all():
            return False
        try:
            dry, wet, t.duration = fut.result()
            t.raw = (dry, wet)
        except Exception as e:  # noqa: BLE001
            t.error = str(e)
            self._fill_sub(t)
            self._remix()
            return False
        self._post(t)
        for o in ([] if isinstance(t, Clip) else self.tracks):   # ścieżki z wklejkami z tej ścieżki – źródło się zmieniło
            if o is not t and o.raw and any(op[0] == "paste" and op[1] == t.path for op in o.ops):
                self._post(o)
        return False

    def _post(self, t):
        """Edycje z osi czasu + przesunięcie: szybkie operacje na gotowych plikach, w tle."""
        if t is self.backing:
            self._bk_shift()
            return
        if t.raw is None:
            return
        t.shift_token += 1
        tok = t.shift_token
        sources = {o.path: o.raw for o in self.tracks if o.raw}
        fut = self.ex.submit(V.prepare_track, *t.raw, [list(op) for op in t.ops], sources, t.offset_ms,
                             os.path.basename(t.path))
        fut.add_done_callback(lambda f: GLib.idle_add(self._posted, t, tok, f))

    def _posted(self, t, tok, fut):
        if tok != t.shift_token or t not in self._all():
            return False
        try:
            r = fut.result()
            t.dry, t.wet = r["dry"], r["wet"]
            self.timeline.set_peaks(t, r["peaks"], r["duration"])
        except Exception as e:  # noqa: BLE001
            t.error = str(e)
        self._fill_sub(t)
        self._remix()
        return False

    def _on_offset(self, sp, t):
        self._note("offset", t, t.offset_ms)
        t.offset_ms = round(sp.get_value())
        if round(t.w["of"].get_value()) != t.offset_ms:
            t.w["of"].set_value(t.offset_ms)
        self.timeline.queue_draw()
        src = self._offset_src.pop(id(t), 0)
        if src:
            GLib.source_remove(src)

        def go():
            self._offset_src.pop(id(t), None)
            L.log(f"{os.path.basename(t.path)}: przesunięcie -> {t.offset_ms:+.0f} ms", tag="ui")
            self._post(t)
            return False
        self._offset_src[id(t)] = GLib.timeout_add(450, go)

    def _remix(self):
        """Przebudowa potoku GStreamer – zebrana w jedną, gdy kilka ścieżek kończy się naraz (14 ścieżek =
        14 przebudów 28 źródeł; teraz jedna po 150 ms)."""
        if getattr(self, "_remix_src", 0):
            GLib.source_remove(self._remix_src)
        self._remix_src = GLib.timeout_add(150, self._remix_now)
        self._update()

    def _remix_now(self):
        self._remix_src = 0
        extra = [self.backing] if self.backing and self.backing.dry else []
        self.mixer.set_tracks(self._all() + extra)
        n = len([t for t in self.tracks if t.dry])
        if n:
            L.log(f"mikser GStreamer: {n} {plural(n, 'stem', 'pl')} × (sucha + efekt) -> audiomixer", tag="mixer")
        self._update()

    # ================================================================ zdarzenia
    def _on_card(self, btn, key):
        if not btn.get_active():
            return
        self.album_preset = key
        self._tile_chosen = True
        self._manual_visible()
        self._preset_batch = []
        try:
            for t in self.tracks:
                if t.preset != key:
                    t.w["dd"].set_selected(V.TRACK_ORDER.index(key))   # wywoła _on_track_preset
        finally:
            batch, self._preset_batch = self._preset_batch, None
        if batch:                                          # kafelek = jedna zmiana do cofnięcia
            self._push_undo(batch[0] if len(batch) == 1 else ("batch", tuple(batch), None))

    def _tl_preset(self, t, rect):
        """Pigułka presetu przy torze: lista presetów, wybór = to samo co lista na karcie ścieżki."""
        if "dd" not in getattr(t, "w", {}):
            return
        pop = Gtk.Popover(has_arrow=True, position=Gtk.PositionType.RIGHT)
        pop.set_parent(self.timeline)
        rx, ry, rw, rh = rect
        r = Gdk.Rectangle()
        r.x, r.y, r.width, r.height = int(rx), int(ry), int(rw), int(rh)
        pop.set_pointing_to(r)
        _preset_pop_css()
        pop.add_css_class("pma-preset-pop")
        keep = self._keep_scroll()
        lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        for k in V.TRACK_ORDER:
            row = Gtk.Box(spacing=6)
            ic = Gtk.Image.new_from_icon_name("object-select-symbolic") if k == t.preset else Gtk.Image()
            ic.set_pixel_size(12)
            row.append(ic)
            row.append(Gtk.Label(label=tr("vp_" + k), xalign=0, hexpand=True))
            lb.append(row)

        def picked(_lb, rw_):
            pop.popdown()
            t.w["dd"].set_selected(rw_.get_index())       # -> _on_track_preset (render, undo jak z karty)
        lb.connect("row-activated", picked)
        pop.set_child(lb)
        pop.connect("closed", lambda p: (keep(), GLib.idle_add(p.unparent), GLib.timeout_add(60, keep)))
        pop.connect("map", lambda p: (keep(), GLib.timeout_add(60, keep)))
        pop.popup()

    def _on_track_preset(self, dd, _p, t):
        key = V.TRACK_ORDER[dd.get_selected()]
        if key == t.preset:
            return
        entry = ("preset", t, (t.preset, t.fx))
        if not self._quiet:
            if self._preset_batch is not None:
                self._preset_batch.append(entry)
            else:
                self._push_undo(entry)
        t.preset = key
        self.timeline.queue_draw()
        L.log(f"{os.path.basename(t.path)}: opcja -> {key}", tag="ui")
        t.fx = V.get_preset(key, self.manual).fx_default
        t.w["fx"].set_value(t.fx)
        self._manual_visible()
        self._render(t)

    def _on_volume(self, s, t):
        self._note("volume", t, t.volume_db)
        t.volume_db = round(s.get_value() * 2) / 2
        self._label_values(t)
        self.mixer.update_volumes()
        self.timeline.queue_draw()

    def level_all(self):
        """Wszystkie wokale na wspólny poziom (−20 LUFS po masteringu = suwak 0 dB); dalej każdy suwakiem osobno."""
        for t in self.tracks:
            if t.w:
                t.w["vol"].set_value(0.0)
        L.log("wyrównano głośność wokali: wszystkie suwaki 0 dB (−20 LUFS)", tag="ui")
        self.win.toast(tr("level_all_done"))

    def _on_fx(self, s, t):
        self._note("fx", t, t.fx)
        t.fx = s.get_value()
        self._label_values(t)
        self.mixer.update_volumes()

    def _on_mute(self, b, t):
        t.mute = b.get_active()
        self.timeline.queue_draw()
        L.log(f"{os.path.basename(t.path)}: {'wyciszona' if t.mute else 'włączona'}", tag="ui")
        self.mixer.update_volumes()

    # ================================================================ odsłuch
    def _sync_play(self):
        p = self.mixer.playing
        self.play_btn.set_icon_name("media-playback-pause-symbolic" if p else "media-playback-start-symbolic")
        self.play_btn.set_tooltip_text(tr("pause") if p else tr("play"))
        if hasattr(self, "tl_play"):
            self.tl_play.set_icon_name("media-playback-pause-symbolic" if p else "media-playback-start-symbolic")

    def _on_level(self, db):
        now = time.monotonic()
        if db > self.peak_hold[0] or now - self.peak_hold[1] > 1.5:
            self.peak_hold = (db, now)
        self.meter.set_value(max(0.0, min(1.0, (db + 60) / 60)))
        self.meter_db.set_text(f"{num(db, '+.1f')} dB" if db > -90 else "−∞ dB")
        hot = self.peak_hold[0] > -1.0
        self.meter_msg.set_text(tr("meter_hot") if hot else tr("meter_ok"))
        self.meter_msg.remove_css_class("error" if not hot else "success")
        self.meter_msg.add_css_class("error" if hot else "success")

    def _tick(self):
        if self.mixer.pipe:
            self.mixer.check_stall()
            d = self.mixer.duration()
            pend = self.mixer.pending_position()
            p = pend if pend is not None else self.mixer.position()
            self.pos.handler_block(self._pos_h)
            self.pos.set_range(0, max(d, 0.1))
            self.pos.set_value(p)
            self.pos.handler_unblock(self._pos_h)
            self.time_lbl.set_text(f"{C.fmt_dur(p)} / {C.fmt_dur(d)}")
            self.timeline.set_position(p)
            sel = self.timeline.selection
            if self.loop_btn.get_active() and sel and self.mixer.playing and self.mixer.pending_position() is None:
                a, b = sel[1], sel[2]                            # pętla zaznaczenia
                if p >= b or p < a - 0.25:
                    self.mixer.seek(a, now=True)
        if not self.mixer.playing:
            self.meter.set_value(0)
        return True

    # ================================================================ scalanie
    def _all(self):
        """Ścieżki i ich klipy (do miksera, scalania, cofania)."""
        return [x for t in self.tracks for x in [t] + t.clips]

    def _ready(self):
        return [t for t in self._all() if t.dry and not t.error]

    def _update(self):
        self._auto_refresh()
        has_any = bool(self.tracks or self.backing)
        self.stack.set_visible_child_name("main" if has_any else "empty")
        self.bottom.set_visible(has_any)
        self.player_bar.set_visible(has_any)
        self.tl_topbar.set_visible(has_any)
        rendering = any(t.dry is None and not t.error for t in self.tracks)
        ok = self._ready()
        self.merge_btn.set_sensitive(bool(ok) and not rendering and not self.busy)
        self.merge_bk_btn.set_visible(bool(self.backing))
        if hasattr(self, "album_btn"):
            self.album_btn.set_visible(bool(self.backing))
            self.album_btn.set_sensitive(not self.busy and not getattr(self, "_job", None))
        self.merge_bk_btn.set_sensitive(bool(ok) and not rendering and not self.busy and bool(self.backing and
                                        self.backing.dry and not self.backing.mute))
        has = self.mixer.pipe is not None
        self.play_btn.set_sensitive(has)
        self.pos.set_sensitive(has)
        if getattr(self, "_job", None):                     # SMART w toku – pasek postępu mówi, ile zostało
            self._job_show()
        elif not self.busy:
            mastering = [t for t in self.tracks if t.dry is None and not t.error and t.preset != "raw"]
            if mastering:                                   # 0.29: preset chosen -> its DSP runs now, visibly
                # 1.2.0: opening a project mostly reads finished renders from the cache – say so
                self.status.set_text(tr("vp_opening_n" if getattr(self, "_opening", False) else "vp_mastering_n",
                                        n=len(mastering)))
                if not getattr(self, "_mst_pulse", None):
                    self.progress.set_visible(True)
                    self._mst_pulse = GLib.timeout_add(120, self._mst_tick)
            elif self.tracks and not rendering:
                self._opening = False                           # project open finished (not at the empty start)
            if mastering:
                pass
            elif rendering:
                self.status.set_text(tr("vp_loading"))
            elif ok:
                self.status.set_text(tr("count_dur", count=count(len(ok), "stem"), dur=C.fmt_dur(max(t.duration for t in ok))))
            else:
                self.status.set_text("")

    def _mst_tick(self):
        if getattr(self, "_job", None) or self.busy or not any(
                t.dry is None and not t.error and t.preset != "raw" for t in self.tracks):
            self._mst_pulse = None
            if not getattr(self, "_job", None) and not self.busy:
                self.progress.set_visible(False)
            return False
        self.progress.pulse()
        return True

    def _default_name(self):
        stems = [os.path.splitext(os.path.basename(t.path))[0] for t in self.tracks]
        pre = os.path.commonprefix(stems).strip(" -_.") if len(stems) > 1 else stems[0]
        if len(pre) >= 3:
            return f"{pre} - {tr('merged_suffix')}.wav"
        return f"{tr('merged_suffix')}.wav"

    def start_merge(self, with_bk=False):
        tracks = [t for t in self._ready() if not t.mute]
        if not tracks:
            return
        if with_bk and not (self.backing and self.backing.dry and not self.backing.mute):
            self.win.toast(tr("merge_no_bk"))
            return
        st = i18n.load_settings()
        d = Adw.AlertDialog(heading=tr("merge_with_bk" if with_bk else "merge_vocals"), body=tr("merge_dlg_body"))
        grp = Adw.PreferencesGroup()
        fmt = Adw.ComboRow(title=tr("merge_fmt"), model=Gtk.StringList.new([tr("mf_" + k) for k in V.MERGE_FORMATS]))
        last = st.get("merge_fmt", "wav24")
        fmt.set_selected(V.MERGE_FORMATS.index(last) if last in V.MERGE_FORMATS else 0)
        grp.add(fmt)
        d.set_extra_child(grp)
        d.add_response("cancel", tr("cancel"))
        d.add_response("save", tr("merge_choose_file"))
        d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("save")

        def resp(_d, r):
            if r != "save":
                return
            key = V.MERGE_FORMATS[fmt.get_selected()]
            st2 = i18n.load_settings()
            st2["merge_fmt"] = key
            i18n.save_settings(st2)
            if self.backing:
                self.backing.in_mix = with_bk
            self._merge_file(tracks, with_bk, key)
        d.connect("response", resp)
        d.present(self.win)

    def _merge_file(self, tracks, with_bk, key):
        ext = ".mp3" if key.startswith("mp3") else ".wav"
        name = os.path.splitext(self._default_name())[0]
        if with_bk:
            name += " + " + tr("bk_short").lower()
        dlg = Gtk.FileDialog(title=tr("merge_save_title"), initial_name=name + ext)
        dlg.set_initial_folder(Gio.File.new_for_path(os.path.dirname(tracks[0].path)))

        def done(d, res):
            try:
                out = d.save_finish(res).get_path()
            except GLib.Error:
                return
            if not out.lower().endswith(ext):
                out += ext
            self._do_merge(tracks, out, with_bk, key)
        dlg.save(self.win, None, done)

    def _do_merge(self, tracks, out, with_bk=False, key="wav24"):
        self.mixer.pause()
        for t in tracks:
            L.log(f"{os.path.basename(t.path)}: {t.preset}, głośność {t.volume_db:+.1f} dB, efekt {int(t.fx)}%",
                  tag="merge")
        self.busy = True
        self.progress.set_visible(True)
        self.progress.pulse()
        self.status.set_text(tr("merging"))
        self._update()
        spec = [dict(dry=t.dry, wet=t.wet, volume_db=t.volume_db, fx=t.fx) for t in tracks]
        if with_bk and self.backing and self.backing.dry:
            b = self.backing
            spec.append(dict(dry=b.dry, wet=None, volume_db=b.volume_db, fx=0))
            L.log(f"podkład w miksie: {os.path.basename(b.path)}, głośność {b.volume_db:+.1f} dB", tag="merge")
        fut = self.ex.submit(V.merge, spec, out, self.fs, key)
        pulse = GLib.timeout_add(120, lambda: (self.progress.pulse(), True)[1])
        fut.add_done_callback(lambda f: GLib.idle_add(self._merged, f, pulse))

    def _merged(self, fut, pulse):
        GLib.source_remove(pulse)
        self.busy = False
        self.progress.set_visible(False)
        self._update()
        try:
            r = fut.result()
        except Exception as e:  # noqa: BLE001
            d = Adw.AlertDialog(heading=tr("error"), body=str(e))
            d.add_response("close", tr("close"))
            d.present(self.win)
            return False
        body = tr("merge_done_body", name=os.path.basename(r["path"]), lufs=r["lufs"], tp=r["true_peak"])
        if r["limited_db"] > 0.05:
            body += tr("merge_limited", db=r["limited_db"])
        self.win.app.notify(tr("notif_merge"), os.path.basename(r["path"]))
        d = Adw.AlertDialog(heading=tr("merge_done_title"), body=body)
        d.add_response("close", tr("close"))
        d.add_response("open", tr("open_folder"))
        d.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)
        d.connect("response", lambda _d, resp: resp == "open" and C.open_folder(self.win, os.path.dirname(r["path"])))
        d.present(self.win)
        return False

    # ================================================================ VOCALS -> ALBUM (0.29)
    def _audible(self, o, objs):
        """Dokładnie jak mikser na żywo (ui/mixer.py): wyciszone nie grają, przy solo grają tylko ścieżki z S."""
        solo = any(getattr(x, "solo", False) for x in objs)
        return not o.mute and (not solo or getattr(o, "solo", False))

    def handoff_spec(self):
        """-> (spec for vocal.merge, fingerprint) of what is heard now (vocals + beat), or (None, reason)."""
        import hashlib
        b = self.backing
        if not (b and b.dry):
            return None, "ho_no_bk"
        objs = self._all() + [b]
        tracks = [t for t in self._ready() if self._audible(t, objs)]
        if not self._audible(b, objs):
            return None, "ho_bk_muted"
        if not tracks:
            return None, "ho_no_vocals"
        spec = [dict(dry=t.dry, wet=t.wet, volume_db=t.volume_db, fx=t.fx) for t in tracks]
        spec.append(dict(dry=b.dry, wet=None, volume_db=b.volume_db, fx=0))
        sig = []
        for x in spec:
            for k in ("dry", "wet"):
                p = x.get(k)
                sig.append(f"{p}|{os.path.getmtime(p) if p and os.path.exists(p) else 0}")
            sig.append(f"{x['volume_db']:.3f}|{x['fx']}")
        return spec, hashlib.sha1("|".join(sig).encode()).hexdigest()[:16]

    def handoff_album(self):
        """„Scal z bitem → ALBUM”: to samo co słychać (te same pliki renderu, głośności, offsety, mute/solo, podkład),
        bez limitera i normalizacji, WAV 32-bit float w katalogu roboczym aplikacji -> jeden utwór w ALBUM.
        Projekt VOCALS się nie zmienia; mastering nie startuje sam."""
        if self.busy or getattr(self, "_job", None):
            self._job_busy_toast()
            return
        d = getattr(self, "_auto_dialog", None)
        if d is not None and d.get_visible():                       # niezaakceptowany SMART AUTO – nie przekazujemy
            self.win.toast(tr("ho_auto_pending"))
            return
        spec, fp = self.handoff_spec()
        if spec is None:
            self.win.toast(tr(fp))
            return
        from ..engine.common import DATA_ROOT
        if not getattr(self, "handoff_slot", None):
            import uuid
            self.handoff_slot = uuid.uuid4().hex[:10]
        dd = os.path.join(DATA_ROOT, "vocals-mix")
        os.makedirs(dd, exist_ok=True)
        name = os.path.splitext(self._default_name())[0]
        out = os.path.join(dd, f"{name} – VOCALS mix [{self.handoff_slot}].wav")
        tmp = out + ".part.wav"
        self.mixer.pause()
        self.busy = True
        self.progress.set_visible(True)
        self.status.set_text(tr("ho_working"))
        self._update()
        fut = self.ex.submit(V.merge, spec, tmp, self.fs, "float", False)
        pulse = GLib.timeout_add(120, lambda: (self.progress.pulse(), True)[1])
        fut.add_done_callback(lambda f: GLib.idle_add(self._handoff_done, f, pulse, tmp, out, fp, name))

    def _handoff_done(self, fut, pulse, tmp, out, fp, name):
        GLib.source_remove(pulse)
        self.busy = False
        self.progress.set_visible(False)
        self._update()
        try:
            r = fut.result()
            os.replace(tmp, out)                                    # gotowy plik pojawia się w całości
        except Exception as e:  # noqa: BLE001
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.win.toast(tr("ho_failed", e=str(e)[:120]))
            L.log(f"VOCALS -> ALBUM: {e}", "error", tag="merge")
            return False
        self.handoff_fp = fp
        live = [t for t in self.tracks if not t.error]
        info = dict(kind="vocals", fp=fp, slot=self.handoff_slot, name=name, lufs=round(r["lufs"], 1),
                    vauto=[sum(1 for t in live if self._auto_applied(t)), len(live)],
                    tp=round(r["true_peak"], 1), seconds=round(r["seconds"], 1), fs=self.fs)
        L.log(f"VOCALS -> ALBUM: {os.path.basename(out)} {r['seconds']:.1f} s, {r['lufs']:.1f} LUFS, "
              f"{r['true_peak']:+.1f} dBTP, 32-bit float, {self.fs} Hz, bez limitera", "ok", tag="merge")
        self.win.album.receive_mix(out, info)
        self.status.set_text(tr("ho_done"))
        self.win.views.set_visible_child_name("album")             # od razu do masteringu
        self.win.toast(tr("ho_done"))
        return False

    # ================================================================ projekt
    def get_state(self):
        b = self.backing
        tl = self.timeline
        heights = dict(base=tl.base_h, focus=tl.focus_mode,
                       custom={t.path: tl.custom_h[id(t)] for t in self.tracks if id(t) in tl.custom_h})
        return dict(preset=self.album_preset, manual=dict(self.manual), heights=heights,
                    role_orphans=[dict(o) for o in getattr(self, "role_orphans", [])],
                    tracks=[dict(path=t.path, track_id=t.track_id, role=dict(t.role) if t.role else None, preset=t.preset, volume_db=t.volume_db, fx=t.fx, mute=t.mute,
                                 manual=dict(t.manual) if t.manual else None,
                                 offset_ms=t.offset_ms, ops=[list(op) for op in t.ops], repair=bool(t.repaired),
                                 smart_off=t.smart_off, vol_lock=bool(getattr(t, "vol_lock", False)), smart_cut=float(getattr(t, "smart_cut", 0.0)),
                                 clips=[dict(path=c.path, preset=c.preset, offset_ms=c.offset_ms,
                                             ops=[list(op) for op in c.ops]) for c in t.clips]) for t in self.tracks],
                    backing=dict(path=b.path, volume_db=b.volume_db, mute=b.mute, in_mix=b.in_mix,
                                 offset_ms=b.offset_ms, ops=[list(op) for op in b.ops]) if b else None,
                    handoff=dict(slot=self.handoff_slot) if getattr(self, "handoff_slot", None) else None)

    @staticmethod
    def _load_ops(ops, clip=False):
        """Saved edit ops -> list. Effects are validated (unknown / broken ones dropped, params normalized);
        a duplicated effect id gets a new one so edit / remove by id stays unambiguous."""
        out, seen = [], set()
        for op in ops or []:
            if not op:
                continue
            if op[0] == "fx":
                op = VFX.valid(op)
                if op is None:
                    continue
                if op[5] in seen:
                    op[5] = VFX.new_id()
                seen.add(op[5])
                out.append(op)
            elif clip or op[0] in ("silence", "paste", "scratch", "trim", "clean"):
                out.append(list(op))
        return out

    def _track_settings(self, t, it):
        """A track's saved settings (project entry) -> the track. Shared by opening a project and by recovering
        a moved file (same content) – so a recovered track is the same track, not a fresh one."""
        t.volume_db = float(it.get("volume_db", 0.0))
        t.fx = float(it.get("fx", V.get_preset(t.preset, self.manual).fx_default))
        t.mute = bool(it.get("mute"))
        if it.get("manual"):
            t.manual = {**V.MANUAL_DEFAULT, **{k: v for k, v in it["manual"].items() if k in V.MANUAL_DEFAULT}}
        t.offset_ms = float(it.get("offset_ms", 0.0))
        t.ops = self._load_ops(it.get("ops", []))
        t._restore_repair = bool(it.get("repair"))
        t.smart_off = bool(it.get("smart_off"))
        t.vol_lock = bool(it.get("vol_lock"))
        t.smart_cut = max(0.0, float(it.get("smart_cut", 0.0) or 0.0))
        for cd in it.get("clips", []):
            if os.path.exists(cd.get("path", "")):
                c = Clip(t, cd["path"], cd.get("preset") if cd.get("preset") in V.TRACK_ORDER else t.preset)
                c.offset_ms = float(cd.get("offset_ms", 0.0))
                c.ops = self._load_ops(cd.get("ops", []), clip=True)
                t.clips.append(c)

    def set_state(self, d, missing):
        if self.busy:
            return
        self.clear()
        self._opening = True                                  # status: "Otwieram projekt…" until renders are back
        self.handoff_slot = (d.get("handoff") or {}).get("slot")
        self.manual.update({k: v for k, v in (d.get("manual") or {}).items() if k in V.MANUAL_DEFAULT})
        for k, (sc, _v) in self.manual_w.items():
            sc.set_value(self.manual[k])
        if self._manual_src:                     # set_value zaplanował render – nie ma jeszcze czego renderować
            GLib.source_remove(self._manual_src)
            self._manual_src = 0
        key = d.get("preset") if d.get("preset") in self.cards else "studio"
        self.cards[key].set_active(True)
        self.album_preset = key
        self._tile_chosen = False          # opening a project is not a tile click: later new files start without preset
        items = [t for t in d.get("tracks", []) if os.path.exists(t.get("path", ""))]
        missing += [t.get("path", "?") for t in d.get("tracks", []) if not os.path.exists(t.get("path", ""))]
        # 1.1.0: roles of tracks whose file is missing are kept (by content) – re-added same file gets them back
        self.role_orphans = []
        for o in list(d.get("role_orphans") or []) + [dict(track_id=t.get("track_id"), name=os.path.basename(t.get("path", "")),
                                                          role=t.get("role"),
                                                          entry={k: v for k, v in t.items() if k not in ("role", "track_id")})
                                                     for t in d.get("tracks", []) if not os.path.exists(t.get("path", ""))]:
            r = RS.clean((o or {}).get("role"))
            if r and r.get("fp") and isinstance(o.get("track_id"), str):
                self.role_orphans.append(dict(track_id=o["track_id"], name=str(o.get("name", "")), role=r,
                                              entry=o.get("entry") if isinstance(o.get("entry"), dict) else None))
        bk = d.get("backing")
        if bk and os.path.exists(bk.get("path", "")):
            self.set_backing(bk["path"], float(bk.get("volume_db", 0)), bool(bk.get("mute")), bool(bk.get("in_mix")),
                             float(bk.get("offset_ms", 0.0)))
            if self.backing:
                self.backing.ops = [list(op) for op in bk.get("ops") or []]
        elif bk:
            missing.append(bk.get("path", "?"))
        if not items:
            self._update()
            return
        if self.fs is None:
            try:
                self.fs = sf.info(sorted(i["path"] for i in items)[0]).samplerate
            except Exception:  # noqa: BLE001
                self.fs = 48000
        new = []
        used_ids = set()
        for it in items:
            t = VTrack(it["path"], it.get("preset") if it.get("preset") in V.TRACK_ORDER else key)
            self._track_settings(t, it)
            tid = it.get("track_id")
            if isinstance(tid, str) and tid and tid not in used_ids:      # old project / duplicate -> fresh id (kept)
                t.track_id = tid
            used_ids.add(t.track_id)
            r = RS.clean(it.get("role"))
            t.role = RS.verify(r, t.path) if r else None                # never dropped; changed file -> "changed"
            new.append(t)
        self.tracks = sorted(new, key=lambda t: os.path.basename(t.path).lower())[:MAX_TRACKS]
        hd = d.get("heights") or {}
        by_path = {t.path: t for t in self.tracks}
        base = int(hd.get("base", 80))
        if base in self._h_btns:
            self._h_btns[base].set_active(True)
        self.tl_focus.set_active(bool(hd.get("focus")))
        self.timeline.set_heights(base=base, custom={id(by_path[p]): int(h) for p, h in (hd.get("custom") or {}).items()
                                                     if p in by_path})
        self._rebuild()
        for t in self._all():
            if getattr(t, "_restore_repair", False):
                self._restore_repaired(t)                 # kopia z cache (albo policzona od nowa) -> render
            else:
                self._render(t)
        self._update()
