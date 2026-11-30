"""Ekran startowy 1.0 („Widmo”): świecące słupki widma u dołu, ikona, nazwa i hasło.
Rysowany w kodzie – jasny / ciemny według motywu systemu, teksty z i18n (PL / EN)."""
import math

import cairo
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk  # noqa: E402

from .. import APP_NAME, VERSION, paths  # noqa: E402
from ..i18n import tr  # noqa: E402

RATIO = 400 / 640
# kolory marki – ciemny i jasny wariant (jak ikona app-dark / app-light)
PAL = {
    True: dict(bg=(0.043, 0.055, 0.114), bg2=(0.086, 0.106, 0.212),
               c=((0.133, 0.827, 0.933), (0.486, 0.361, 1.0), (0.925, 0.282, 0.600))),
    False: dict(bg=(0.969, 0.973, 0.992), bg2=(0.902, 0.914, 0.965),
                c=((0.0, 0.447, 1.0), (0.427, 0.157, 0.851), (0.878, 0.082, 0.478))),
}
N_BARS = 64


class Splash(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, decorated=False, resizable=False)
        self.dark = Adw.StyleManager.get_default().get_dark()
        self.add_css_class("splash")
        self.add_css_class("splash-dark" if self.dark else "splash-light")
        self.set_title(APP_NAME)
        w = 640
        try:
            mon = Gdk.Display.get_default().get_monitors().get_item(0)
            geo = mon.get_geometry()
            w = int(max(640, min(900, geo.width * 0.42)))
        except Exception:  # noqa: BLE001
            pass
        h = int(w * RATIO)
        self.set_default_size(w, h)
        s = w / 640.0
        self._phase = 0.0
        self._frac = 0.0

        frame = Gtk.Overlay()
        frame.add_css_class("splash-frame")
        frame.set_overflow(Gtk.Overflow.HIDDEN)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(w, h)
        self.area.set_draw_func(self._draw)
        frame.set_child(self.area)

        head = Gtk.Box(spacing=int(16 * s), halign=Gtk.Align.START, valign=Gtk.Align.START)
        head.set_margin_start(int(40 * s))
        head.set_margin_top(int(36 * s))
        icon = Gtk.Image.new_from_file(paths.data("icons", "app-dark.svg" if self.dark else "app-light.svg"))
        icon.set_pixel_size(int(84 * s))
        icon.set_valign(Gtk.Align.START)
        head.append(icon)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, valign=Gtk.Align.START)
        sub = Gtk.Label(label="LINUX PROJECT", xalign=0)
        sub.add_css_class("splash-kicker")
        name = Gtk.Label(label="MASTERING AUDIO", xalign=0)
        name.add_css_class("splash-name")
        tag = Gtk.Label(label=tr("splash_tag"), xalign=0)
        tag.add_css_class("splash-tag")
        for lab in (sub, name, tag):
            txt.append(lab)
        head.append(txt)
        frame.add_overlay(head)
        self._fonts(s)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=int(6 * s), valign=Gtk.Align.END)
        box.set_margin_start(int(40 * s))
        box.set_margin_end(int(40 * s))
        box.set_margin_bottom(int(22 * s))
        self.bar = Gtk.ProgressBar()
        self.bar.add_css_class("splash-progress")
        row = Gtk.Box(spacing=12)
        self.status = Gtk.Label(label=tr("loading_engine"), xalign=0, hexpand=True)
        self.status.add_css_class("splash-status")
        ver = Gtk.Label(label=f"v{VERSION} · {tr('made_by')} · {tr('supported_by')}", xalign=1)
        ver.add_css_class("splash-status")
        row.append(self.status)
        row.append(ver)
        box.append(self.bar)
        box.append(row)
        frame.add_overlay(box)
        self.set_child(frame)
        self.area.add_tick_callback(self._tick)

    def _fonts(self, s):
        """Wielkość nazwy jak dotąd (40 px przy 640 px szerokości), skalowana z oknem."""
        css = Gtk.CssProvider()
        css.load_from_string(f"""
            .splash-kicker {{ font-size: {13 * s:.1f}px; letter-spacing: {6 * s:.1f}px; }}
            .splash-name {{ font-size: {40 * s:.1f}px; font-weight: 600; letter-spacing: {1 * s:.1f}px; }}
            .splash-tag {{ font-size: {12 * s:.1f}px; margin-top: {6 * s:.1f}px; }}
        """)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 3)

    def _tick(self, _w, _clock):
        self._phase += 0.035
        self.area.queue_draw()
        return True

    def _draw(self, _a, cr, w, h):
        p = PAL[self.dark]
        g = cairo.RadialGradient(w * 0.7, h * 0.35, 0, w * 0.7, h * 0.35, w * 0.75)
        g.add_color_stop_rgb(0, *p["bg2"])
        g.add_color_stop_rgb(1, *p["bg"])
        cr.set_source(g)
        cr.paint()
        s = w / 640.0
        base, step, bw = h * 0.825, (w - 40 * s) / N_BARS, 6 * s
        c1, c2, c3 = p["c"]
        for i in range(N_BARS):
            env = math.sin(i / N_BARS * math.pi)
            mv = abs(math.sin(i * 0.31 + self._phase) * math.cos(i * 0.09 - self._phase * 0.6))
            bh = (14 + 70 * mv + 26 * env) * s
            x, y = 20 * s + i * step, base - bh
            grad = cairo.LinearGradient(0, base, 0, y)
            grad.add_color_stop_rgb(0, *c1)
            grad.add_color_stop_rgb(0.6, *c2)
            grad.add_color_stop_rgb(1, *c3)
            cr.set_source(grad)
            r = bw / 2
            cr.new_path()
            cr.arc(x + r, y + r, r, math.pi, 0)
            cr.arc(x + r, base - r, r, 0, math.pi)
            cr.close_path()
            cr.push_group()
            cr.fill()
            cr.pop_group_to_source()
            cr.paint_with_alpha(0.35 + 0.65 * env)
        # cienka linia podstawy w kolorach marki
        lg = cairo.LinearGradient(0, 0, w, 0)
        for t, c in ((0, c1), (0.55, c2), (1, c3)):
            lg.add_color_stop_rgba(t, *c, 0.35)
        cr.set_source(lg)
        cr.rectangle(20 * s, base + 3 * s, w - 40 * s, max(1, s))
        cr.fill()

    def update(self, fraction, text=None):
        self.bar.set_fraction(fraction)
        if text:
            self.status.set_text(text)
        return False
