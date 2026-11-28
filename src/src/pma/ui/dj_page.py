"""DJ booth window: two vinyl decks (beat / acapella or scratch sample), a mixer with a scratch
crossfader, live mouse scratching on the platters and recording the performance as a new track."""
import math
from concurrent.futures import ThreadPoolExecutor
import os
import time

import numpy as np
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from ..engine import dj as DJ  # noqa: E402
from ..engine import scratch as SC  # noqa: E402
from ..engine.common import load as load_audio  # noqa: E402
from ..i18n import tr  # noqa: E402

CSS = b"""
.dj-deck { padding: 10px; border-radius: 14px; background: alpha(currentColor, 0.05); }
.dj-name { font-weight: bold; }
.dj-time { font-family: monospace; font-size: 1.2em; }
.dj-auto-on { background: #e01b24; color: white; font-weight: bold; }
.dj-auto-lbl-on { color: #e01b24; font-weight: bold; }
.dj-cut { min-width: 90px; min-height: 48px; font-weight: bold; }
"""


def _to48k(x, fs):
    if fs == DJ.FS:
        return x
    from scipy.signal import resample_poly
    g = math.gcd(int(fs), DJ.FS)
    return resample_poly(x, DJ.FS // g, int(fs) // g, axis=0).astype(np.float32)


class Platter(Gtk.DrawingArea):
    """Vinyl you can grab: drag around the centre = scratch (clockwise forward, counter-clockwise back)."""

    def __init__(self, deck, color):
        super().__init__()
        self.deck, self.color = deck, color
        self.set_content_width(220)
        self.set_content_height(220)
        self.set_draw_func(self._draw)
        g = Gtk.GestureDrag()
        g.connect("drag-begin", self._begin)
        g.connect("drag-update", self._update)
        g.connect("drag-end", lambda *_: self.deck.release())
        self.add_controller(g)
        self._last = None
        self._start = (0, 0)

    def _angle(self, x, y):
        w, h = self.get_width(), self.get_height()
        return math.atan2(y - h / 2, x - w / 2)

    def _begin(self, g, x, y):
        self._start = (x, y)
        self._last = self._angle(x, y)
        self.deck.grab()

    def _update(self, g, dx, dy):
        a = self._angle(self._start[0] + dx, self._start[1] + dy)
        d = a - self._last
        d = (d + math.pi) % (2 * math.pi) - math.pi
        self._last = a
        self.deck.move(d / (2 * math.pi) * DJ.REV_S)

    def _draw(self, area, cr, w, h):
        r = min(w, h) / 2 - 4
        cx, cy = w / 2, h / 2
        cr.set_source_rgb(0.07, 0.07, 0.08)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        cr.set_line_width(1)
        for k in range(8, int(r) - int(r * 0.36), 6):         # grooves
            cr.set_source_rgba(1, 1, 1, 0.05 + 0.03 * (k % 12 == 0))
            cr.arc(cx, cy, r - k, 0, 2 * math.pi)
            cr.stroke()
        ang = (self.deck.pos / DJ.FS) / DJ.REV_S * 2 * math.pi
        cr.set_source_rgb(*self.color)
        cr.arc(cx, cy, r * 0.34, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)                              # sticker marker – shows rotation
        cr.set_line_width(5)
        cr.move_to(cx + math.cos(ang) * r * 0.36, cy + math.sin(ang) * r * 0.36)
        cr.line_to(cx + math.cos(ang) * r * 0.95, cy + math.sin(ang) * r * 0.95)
        cr.stroke()
        cr.set_source_rgb(0.9, 0.9, 0.9)
        cr.arc(cx, cy, 5, 0, 2 * math.pi)
        cr.fill()
        if getattr(self, "auto", False):
            cr.set_source_rgba(0.88, 0.1, 0.14, 0.9)
            cr.set_line_width(6)
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.stroke()
        elif self.deck.touch:
            cr.set_source_rgba(1, 1, 1, 0.25)
            cr.set_line_width(4)
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.stroke()


class DJWindow(Adw.Window):
    def __init__(self, page):
        super().__init__(title=tr("dj_title"), default_width=1240, default_height=700)
        self.page = page
        self.set_transient_for(page.win)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, 800)
        self.eng = DJ.DJEngine()
        self.ex = ThreadPoolExecutor(max_workers=3)   # app pool is multi-process: closures can't go there
        self.eng.decks[0].loop = True
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        tv.add_top_bar(hb)
        self.toasts = Adw.ToastOverlay()
        root = Gtk.Box(spacing=14, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        self.w = [{}, {}]
        root.append(self._deck_ui(0, (0.85, 0.25, 0.2), ["dj_src_beat", "dj_src_nobeat"]))
        root.append(self._mixer_ui())
        self._acas = self._acapella_tracks()
        root.append(self._deck_ui(1, (0.2, 0.55, 0.9),
                                  [os.path.basename(t.path) for t in self._acas] or ["dj_no_aca"]))
        sc = Gtk.ScrolledWindow(child=root, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.toasts.set_child(sc)
        tv.set_content(self.toasts)
        help_lbl = Gtk.Label(label=tr("dj_keys"), wrap=True, margin_bottom=8, css_classes=["dim-label"])
        tv.add_bottom_bar(help_lbl)
        self.set_content(tv)
        k = Gtk.EventControllerKey()
        k.connect("key-pressed", self._key, True)
        k.connect("key-released", self._key, False)
        self.add_controller(k)
        self.connect("close-request", self._close)
        self.eng.start("fakesink sync=true" if os.environ.get("PMA_FAKESINK") else None)
        self._tick = GLib.timeout_add(33, self._refresh)
        self._load_default(0, 0)
        self._load_default(1, 0)

    # -------------------------------------------------------------- UI
    def _deck_ui(self, i, color, sources):
        deck = self.eng.decks[i]
        w = self.w[i]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, css_classes=["dj-deck"])
        w["name"] = Gtk.Label(label="—", css_classes=["dj-name"], ellipsize=3)
        box.append(Gtk.Label(label=tr("dj_deck_a" if i == 0 else "dj_deck_b"), css_classes=["title-3"]))
        w["sources"] = sources
        dd = Gtk.DropDown.new_from_strings([tr(s_) for s_ in sources])
        dd.connect("notify::selected", lambda d, _p: self._load_default(i, d.get_selected()))
        w["dd"] = dd
        box.append(dd)
        box.append(w["name"])
        w["platter"] = Platter(deck, color)
        box.append(w["platter"])
        w["time"] = Gtk.Label(label="0:00.0", css_classes=["dj-time"])
        box.append(w["time"])
        w["pos"] = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.001)
        w["pos"].set_draw_value(False)
        w["pos"].set_tooltip_text(tr("dj_seek_tip"))
        w["pos"].connect("change-value", lambda sc, _t, v: self._seek(i, v) or False)
        box.append(w["pos"])
        row = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        w["play"] = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text=tr("dj_play"))
        w["play"].connect("clicked", lambda *_: self._toggle_play(i))
        cue = Gtk.Button(label=tr("dj_cue"), tooltip_text=tr("dj_cue_tip"))
        cue.connect("clicked", lambda *_: self._cue(i))
        setc = Gtk.Button(label=tr("dj_set_cue"), tooltip_text=tr("dj_set_cue_tip"))
        setc.connect("clicked", lambda *_: setattr(deck, "cue", deck.pos))
        loop = Gtk.ToggleButton(label=tr("dj_loop"), active=deck.loop or i == 0)
        loop.connect("toggled", lambda b: setattr(deck, "loop", b.get_active()))
        for b in (w["play"], cue, setc, loop):
            row.append(b)
        if i == 1:                                  # acapella runs with the beat, aligned like in the project
            self.sync = Gtk.ToggleButton(label=tr("dj_sync"), tooltip_text=tr("dj_sync_tip"), active=True)
            row.append(self.sync)
        box.append(row)
        pitch = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -8, 8, 0.1)
        pitch.set_value(0)
        pitch.add_mark(0, Gtk.PositionType.BOTTOM, None)
        pitch.connect("value-changed", lambda s: setattr(deck, "pitch", 1 + s.get_value() / 100))
        box.append(self._labeled(tr("dj_pitch"), pitch))
        gain = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1.5, 0.01)
        gain.set_value(1.0)
        gain.connect("value-changed", lambda s: setattr(deck, "gain", s.get_value()))
        box.append(self._labeled(tr("dj_gain"), gain))
        return box

    def _labeled(self, text, widget):
        b = Gtk.Box(spacing=6)
        b.append(Gtk.Label(label=text, width_chars=8, xalign=0))
        widget.set_hexpand(True)
        b.append(widget)
        return b

    def _mixer_ui(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, valign=Gtk.Align.CENTER)
        box.set_size_request(240, -1)
        box.append(Gtk.Label(label=tr("dj_mixer"), css_classes=["title-3"]))
        self.meter = Gtk.LevelBar(min_value=0, max_value=1)
        box.append(self.meter)
        curve = Gtk.DropDown.new_from_strings([tr("dj_curve_scratch"), tr("dj_curve_mix")])
        curve.connect("notify::selected", lambda d, _p: setattr(self.eng, "curve", ("scratch", "mix")[d.get_selected()]))
        box.append(self._labeled(tr("dj_curve"), curve))
        self.xf = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.xf.set_value(0.5)
        self.xf.set_draw_value(False)
        self.xf.add_mark(0, Gtk.PositionType.BOTTOM, "A")
        self.xf.add_mark(1, Gtk.PositionType.BOTTOM, "B")
        self.xf.connect("value-changed", lambda s: setattr(self.eng, "xfade", s.get_value()))
        box.append(Gtk.Label(label=tr("dj_xfader")))
        box.append(self.xf)
        cut = Gtk.Button(label=tr("dj_cut"), tooltip_text=tr("dj_cut_tip"), css_classes=["dj-cut", "destructive-action"],
                         halign=Gtk.Align.CENTER)
        press = Gtk.GestureClick()
        press.connect("pressed", lambda *_: setattr(self.eng, "cut_b", True))
        press.connect("released", lambda *_: setattr(self.eng, "cut_b", False))
        press.connect("stopped", lambda *_: setattr(self.eng, "cut_b", False))
        cut.add_controller(press)
        box.append(cut)
        master = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1.5, 0.01)
        master.set_value(self.eng.master)
        master.connect("value-changed", lambda s: setattr(self.eng, "master", s.get_value()))
        box.append(self._labeled(tr("dj_master"), master))
        box.append(Gtk.Separator())
        box.append(Gtk.Label(label=tr("dj_auto"), css_classes=["title-4"]))
        modes = DJ.AUTO_MODES
        am = Gtk.DropDown.new_from_strings([tr("dj_t_" + m) for m in modes])
        am.connect("notify::selected", lambda d, _p: setattr(self.eng.auto, "mode", modes[d.get_selected()]))
        box.append(am)
        reach = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.1, 0.8, 0.05)
        reach.set_value(self.eng.auto.reach)
        reach.connect("value-changed", lambda s_: setattr(self.eng.auto, "reach", s_.get_value()))
        box.append(self._labeled(tr("dj_reach"), reach))
        self.auto_btn = Gtk.ToggleButton(label=tr("dj_auto_btn"), tooltip_text=tr("dj_auto_tip"),
                                         css_classes=["suggested-action"], halign=Gtk.Align.CENTER)
        self.auto_btn.connect("toggled", self._auto)
        box.append(self.auto_btn)
        self.auto_lbl = Gtk.Label(label=tr("dj_bpm", bpm=f"{self.eng.auto.bpm:.1f}"), wrap=True,
                                  css_classes=["dim-label"])
        box.append(self.auto_lbl)
        self.rec = Gtk.ToggleButton(tooltip_text=tr("dj_rec_tip"), halign=Gtk.Align.CENTER)
        self.rec.set_child(Gtk.Label(label="● " + tr("dj_rec")))
        self.rec.connect("toggled", self._rec)
        box.append(self.rec)
        return box

    # -------------------------------------------------------------- sources
    def _acapella_tracks(self):
        return [t for t in self.page.tracks if getattr(t, "path", None) and os.path.exists(t.path)]

    def _load_default(self, i, sel):
        """Deck A: the project's backing track (or no beat – silent click-free loop that keeps the tempo).
        Deck B: one of the vocal tracks open in the project (acapella)."""
        if i == 0:
            b = self.page.backing
            if sel == 1 or not (b and os.path.exists(b.path)):
                if sel == 0:
                    self.toast(tr("dj_no_beat"))
                bpm = self.eng.auto.bpm
                self._set(0, np.zeros((int(DJ.FS * 60 / bpm * 16), 2), np.float32), tr("dj_src_nobeat"))
                self.eng.auto.bar0 = 0.0
                return
            return self._load_paths(0, [b.path], os.path.basename(b.path))
        if not self._acas:
            return self.toast(tr("dj_no_aca"))
        t = self._acas[min(sel, len(self._acas) - 1)]
        b = self.page.backing
        self._b_off = ((b.offset_ms if b else 0.0) - t.offset_ms) / 1000   # vocal time = beat time + this
        self._load_paths(1, [t.path], os.path.basename(t.path))

    def _load_paths(self, i, paths, name):
        def job():
            out = None
            for p in paths:
                x, fs = load_audio(p)
                x = _to48k(x, fs)
                if x.shape[1] == 1:
                    x = np.repeat(x, 2, axis=1)
                if out is None:
                    out = x
                else:                                  # acapella over the beat: sum, from the start
                    n = max(len(out), len(x))
                    out = np.pad(out, ((0, n - len(out)), (0, 0))) + np.pad(x, ((0, n - len(x)), (0, 0)))
            return out
        self.w[i]["name"].set_label(tr("dj_loading"))
        if i == 0:
            self._detect(paths[0])
        fut = self.ex.submit(job)
        fut.add_done_callback(lambda f: GLib.idle_add(self._loaded, i, f, name))

    def _loaded(self, i, f, name):
        try:
            self._set(i, f.result(), name)
        except Exception as e:  # noqa: BLE001
            self.toast(str(e))
        return False

    def _set(self, i, x, name):
        with self.eng.lock:
            self.eng.decks[i].load(x, name)
        self.w[i]["name"].set_label(name)
        if i == 1 and self.sync.get_active() and self.eng.decks[0].playing and not self.eng.auto.on:
            self._sync_b()

    # -------------------------------------------------------------- actions
    def _toggle_play(self, i):
        d = self.eng.decks[i]
        if d.pos >= d.length - 1:
            d.pos = d.cue
        d.playing = not d.playing
        if i == 0 and self.sync.get_active() and not self.eng.auto.on:
            self._sync_b()

    def _sync_b(self):
        """Deck B follows deck A: same song time (project offsets kept), starts/stops with the beat."""
        a, b = self.eng.decks
        with self.eng.lock:
            p = (a.pos / DJ.FS + getattr(self, "_b_off", 0.0)) * DJ.FS
            b.pos = b.hand = float(np.clip(p, 0, b.length - 1))
            b.playing = a.playing
            b.rate = a.rate

    def _seek(self, i, frac):
        d = self.eng.decks[i]
        frac = min(1.0, max(0.0, frac))
        with self.eng.lock:
            d.pos = d.hand = frac * (d.length - 1)
            if i == 1 and self.eng.auto.on:
                d.cue = self._loud_from(d, d.pos)
        if i == 0 and self.sync.get_active() and not self.eng.auto.on:
            self._sync_b()

    @staticmethod
    def _loud_from(d, start):
        """First clearly audible spot (a word) from `start` on – scratching silence makes no sound."""
        x = d.x[int(start):int(start) + DJ.FS * 20, 0]
        hop = DJ.FS // 100
        if len(x) < hop * 2:
            return start
        e = np.sqrt(np.mean(x[:len(x) // hop * hop].reshape(-1, hop) ** 2, axis=1))
        top = np.abs(d.x[:, 0]).max() or 1.0
        hits = np.nonzero(e > max(0.08 * top, 1e-4))[0]
        return float(start + (hits[0] * hop if len(hits) else 0))

    def _cue(self, i):
        d = self.eng.decks[i]
        with self.eng.lock:
            d.pos = d.cue
            d.hand = d.cue

    def _key(self, ctl, keyval, code, state, down):
        k = Gdk.keyval_name(keyval) or ""
        k = k.lower()
        if down and k == "a":
            self.auto_btn.set_active(not self.auto_btn.get_active())
            return True
        if k in ("x", "shift_l"):                   # hold = crossfader cut on deck B
            self.eng.cut_b = down
            return True
        if not down:
            return False
        if k == "space":
            self._toggle_play(0)
        elif k in ("return", "b"):
            self._toggle_play(1)
        elif k == "c":
            self._cue(1)
        elif k == "z":
            self.xf.set_value(0.0 if self.xf.get_value() > 0.5 else 1.0)
        else:
            return False
        return True

    def _auto(self, btn):
        on = btn.get_active()
        btn.set_label(tr("dj_auto_on") if on else tr("dj_auto_btn"))
        (btn.add_css_class if on else btn.remove_css_class)("dj-auto-on")
        (self.auto_lbl.add_css_class if on else self.auto_lbl.remove_css_class)("dj-auto-lbl-on")
        self.w[1]["platter"].auto = on
        a, b = self.eng.decks
        with self.eng.lock:
            self.eng.auto.on = on
            self.eng.auto.gate = 0.0
            if on:
                b.playing = False
                b.cue = self._loud_from(b, b.pos)
                b.hand = b.pos = b.cue
                if self.xf.get_value() in (0.0, 1.0):
                    self.xf.set_value(0.5)
            else:
                b.release()
        if not on and self.sync.get_active():
            self._sync_b()
        if on and not a.playing:
            a.playing = True

    def _detect(self, path):
        def got(f):
            try:
                bpm, _beat0, bar0 = f.result()
                self.eng.auto.bpm, self.eng.auto.bar0 = bpm, bar0
                self.page._bpm = bpm
                self.auto_lbl.set_label(tr("dj_bpm", bpm=f"{bpm:.1f}"))
            except Exception:  # noqa: BLE001
                pass
            return False
        self.ex.submit(SC.detect_grid, path, "rap").add_done_callback(lambda f: GLib.idle_add(got, f))

    def _rec(self, btn):
        if btn.get_active():
            self.eng.rec_start()
            self._rec_t = time.time()
            return
        y = self.eng.rec_stop()
        if y is None or len(y) < DJ.FS // 4:
            return
        os.makedirs(SC.OUT_DIR, exist_ok=True)
        out = os.path.join(SC.OUT_DIR, time.strftime("dj-take-%Y%m%d-%H%M%S.wav"))
        from ..engine.common import atomic_write
        atomic_write(out, y, DJ.FS, "FLOAT")
        self.page.add_dj_take(out)
        self.toast(tr("dj_rec_added", s=f"{len(y) / DJ.FS:.1f}"))

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=3))
        return False

    def _refresh(self):
        for i, d in enumerate(self.eng.decks):
            w = self.w[i]
            w["platter"].queue_draw()
            s = d.pos / DJ.FS
            w["time"].set_label(f"{int(s // 60)}:{s % 60:04.1f}")
            w["pos"].set_value(d.pos / max(1, d.length - 1))
            w["play"].set_icon_name("media-playback-pause-symbolic" if d.playing else "media-playback-start-symbolic")
        self.meter.set_value(min(1.0, self.eng.level))
        if self.eng.auto.on:
            t = self.eng.auto.now
            self.auto_lbl.set_label(tr("dj_bpm", bpm=f"{self.eng.auto.bpm:.1f}") + " · " +
                                    (tr("dj_t_" + t) if t else tr("dj_rest")))
        return True

    def _close(self, *_):
        if self.rec.get_active():
            self.rec.set_active(False)
        GLib.source_remove(self._tick)
        self.eng.stop()
        self.ex.shutdown(wait=False, cancel_futures=True)
        return False
