"""SMART REPORT charts (0.28): one panel, opened with „Pokaż wykresy”. Stage 4: Spectrum Before / After / Reference.

Data = MaterialProfile facets (intel.profile): the same 1/3-octave analysis (analysis.band_frames, 0.1 s hop,
0.4 s window, averaged over the whole file) for every curve, read from the cache when the file was already
measured. Curves are loudness-matched for viewing only (each minus its integrated LUFS) – the exported material
is never changed. One fixed dB scale for all curves (hidden curves included), no per-curve auto-scaling.
"""
import math
import threading

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402

from ..i18n import tr  # noqa: E402
from . import themes  # noqa: E402
from .album_chart import AlbumChart, _minus  # noqa: E402

FMIN, FMAX = 20.0, 20000.0
RANGE_DB = 60                       # fixed visible range below the top line
ZONES = [(20, 250, "ch_bass"), (250, 4000, "ch_mid"), (4000, 20000, "ch_high")]
TICKS = {20: "20", 50: "50", 100: "100", 200: "200", 500: "500", 1000: "1k", 2000: "2k", 5000: "5k",
         10000: "10k", 20000: "20k"}
ROLES = ("before", "after", "ref")


def curve_from_profile(p, role, label=""):
    """MaterialProfile -> curve dict (bands Hz, dB relative to integrated loudness). Silent bands -> None.
    Bands above the file's Nyquist (or above 20 kHz) are dropped: no invented data."""
    sp, lo = p["facets"]["spectrum"], p["facets"]["loudness"]
    lufs = lo["integrated"]
    ny = p.get("fs", 48000) / 2 * 0.98
    pts = []
    for f, v in zip(sp["bands"], sp["db"]):
        if f > FMAX or f > ny:
            continue
        pts.append((float(f), None if v is None or v <= -100 or lufs <= -69 else round(float(v) - lufs, 2)))
    return dict(role=role, label=label, bands=[f for f, _ in pts], db=[v for _, v in pts], lufs=lufs,
                fs=p.get("fs"), seconds=p.get("seconds", 0.0), mono=p["facets"]["stereo"].get("mono", False))


def scale_of(curves):
    """(top, bottom) shared by all curves: top = loudest band rounded up to 6 dB, fixed RANGE_DB below."""
    vals = [v for c in curves for v in c["db"] if v is not None]
    top = 6.0 * math.ceil((max(vals) if vals else 0.0) / 6.0) + 6.0
    return top, top - RANGE_DB


def notes_for(curves):
    """Honest limitations shown under the chart (keys of i18n)."""
    out = []
    roles = {c["role"]: c for c in curves}
    if "ref" in roles:
        out.append("ch_note_ref")                   # the reference is another song – a target colour, not a score
    if any(c["seconds"] < 10 for c in curves):
        out.append("ch_note_short")
    rates = {c["fs"] for c in curves}
    if len(rates) > 1 and min(rates) < 44100:
        out.append("ch_note_rate")
    if any(c["lufs"] <= -69 for c in curves):
        out.append("ch_note_silent")
    out.append("ch_note_match")                     # loudness-matched view only
    return out


class SpectrumCompare(AlbumChart):
    def __init__(self, height=260):
        super().__init__()
        self.set_content_height(height)
        self.curves, self.visible = [], {r: True for r in ROLES}
        self.items = [1]
        self.active = None              # role being heard in the A/B player (None = no player)

    def set_curves(self, curves):
        self.curves = curves
        self.queue_draw()

    def color(self, role):
        pal = themes.palette()
        if role == "after":
            return pal["after"][0]
        if role == "ref":
            return pal["target"]
        b = pal["before"]
        if b:
            return b[:3]
        c = self.get_color()
        return (c.red, c.green, c.blue)

    def _draw(self, _area, cr, w, h):
        left, right, top, bottom = 44, 12, 22, 24
        pw, ph = w - left - right, h - top - bottom
        if pw < 60 or ph < 40:
            return
        hi, lo = scale_of(self.curves)
        lf, lF = math.log10(FMIN), math.log10(FMAX)

        def X(f):
            return left + (math.log10(f) - lf) / (lF - lf) * pw

        def Y(v):
            return top + (hi - max(lo, min(hi, v))) / (hi - lo) * ph
        cr.set_line_width(1)
        for i, (a, b, key) in enumerate(ZONES):               # bass / mid / high areas
            self._fg(cr, 0.035 if i % 2 == 0 else 0.0)
            cr.rectangle(X(a), top, X(b) - X(a), ph)
            cr.fill()
            self._text(cr, (X(a) + X(b)) / 2, top - 8, tr(key), 9, "center", 0.6, bold=True)
            if i:
                self._fg(cr, 0.18)
                cr.set_dash([3, 3])
                cr.move_to(X(a) + 0.5, top)
                cr.line_to(X(a) + 0.5, top + ph)
                cr.stroke()
                cr.set_dash([])
        v = int(hi)
        while v >= lo:
            self._fg(cr, 0.08)
            cr.move_to(left, Y(v) + 0.5)
            cr.line_to(left + pw, Y(v) + 0.5)
            cr.stroke()
            self._text(cr, left - 6, Y(v) + 4, _minus(f"{v:d}"), 9, "right", 0.55)
            v -= 12
        for f, lab in TICKS.items():
            self._fg(cr, 0.06)
            cr.move_to(X(f) + 0.5, top)
            cr.line_to(X(f) + 0.5, top + ph)
            cr.stroke()
            self._text(cr, min(max(X(f), left + 8), left + pw - 8), h - 7, lab, 9, "center", 0.55)
        self._text(cr, left - 6, top - 8, "dB", 8, "right", 0.45)
        self._text(cr, left + pw, h - 7 - 12, "Hz", 8, "right", 0.0)
        pal = themes.palette()
        for c in sorted(self.curves, key=lambda c: ROLES.index(c["role"])):
            if not self.visible.get(c["role"], True):
                continue
            rgb = self.color(c["role"])
            heard = self.active is None or c["role"] in (self.active, "ref")
            em = self.active is not None and c["role"] == self.active
            segs, cur = [], []
            for f, v in zip(c["bands"], c["db"]):
                if v is None:                             # gap = no data (silent band), not a dip to −∞
                    if len(cur) > 1:
                        segs.append(cur)
                    cur = []
                    continue
                cur.append((X(max(f, FMIN)), Y(v)))
            if len(cur) > 1:
                segs.append(cur)
            for pts in segs:
                if c["role"] == "after":
                    cr.move_to(pts[0][0], top + ph)
                    for x, y in pts:
                        cr.line_to(x, y)
                    cr.line_to(pts[-1][0], top + ph)
                    cr.close_path()
                    cr.set_source_rgba(*rgb, 0.12 if heard else 0.04)
                    cr.fill()
                    if pal.get("glow") and heard:
                        self._poly(cr, pts)
                        cr.set_source_rgba(*rgb, 0.12)
                        cr.set_line_width(6)
                        cr.stroke()
                self._poly(cr, pts)
                cr.set_source_rgba(*rgb, 0.95 if heard else 0.35)
                cr.set_line_width(3.0 if em else (2.2 if c["role"] == "after" else 1.6) if heard else 1.2)
                if c["role"] == "ref":
                    cr.set_dash([6, 4])
                cr.stroke()
                cr.set_dash([])

    @staticmethod
    def _poly(cr, pts):
        cr.move_to(*pts[0])
        for i in range(len(pts) - 1):
            p0 = pts[i - 1] if i else pts[i]
            p1, p2 = pts[i], pts[i + 1]
            p3 = pts[i + 2] if i + 2 < len(pts) else p2
            cr.curve_to(p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6,
                        p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, p2[0], p2[1])



# ====================================================================== stage 5: waveform, dynamics, stereo, loudness
def _fmt_t(sec):
    m, s = divmod(int(round(sec)), 60)
    return f"{m}:{s:02d}"


def metrics_of(p):
    """Single values from the profile (measured, never derived from each other)."""
    lo, core, st = p["facets"]["loudness"], p.get("core") or {}, p["facets"]["stereo"]
    corr = [c for c in st.get("corr", []) if c is not None]
    return dict(lufs=lo["integrated"], tp=lo["true_peak"], lra=lo["lra"], crest=core.get("crest"),
                width=None if st.get("mono") or (core.get("width") or {}).get("mid") is None
                else round(100.0 * core["width"]["mid"] / (1.0 + core["width"]["mid"]), 1),   # side share, %
                corr=None if st.get("mono") else core.get("corr"),
                corr_min=None if st.get("mono") or not corr else float(min(corr)),
                mono_loss=None if st.get("mono") else st.get("mono_loss"), mono=bool(st.get("mono")),
                seconds=p.get("seconds", 0.0))


def dynamics_verdict(b, a):
    """Preserved / limited / changed – from measured crest (PLR) and LRA of Before and After."""
    if b.get("crest") is None or a.get("crest") is None:
        return None
    dc, dl = a["crest"] - b["crest"], a["lra"] - b["lra"]
    if abs(dc) <= 1.0 and abs(dl) <= 1.0:
        return "ch_dyn_kept"
    if dc < -1.0 or dl < -1.5:
        return "ch_dyn_limited"
    return "ch_dyn_changed"


def stereo_warnings(m):
    out = []
    if m["mono"]:
        return out
    if m["mono_loss"] is not None and m["mono_loss"] > 3.0:
        out.append(("ch_st_monoloss", m["mono_loss"]))
    if m["corr_min"] is not None and m["corr_min"] < -0.2:
        out.append(("ch_st_negcorr", m["corr_min"]))
    return out


class _TimeChart(AlbumChart):
    """Shared time axis (seconds of the longest file) for the time-based charts."""
    def __init__(self, height):
        super().__init__()
        self.set_content_height(height)
        self.series, self.visible, self.items = [], {r: True for r in ROLES}, [1]
        self.cursor, self.active = None, None     # playback position (s) from the A/B player, heard role

    def set_series(self, series):
        self.series = series
        self.queue_draw()

    def color(self, role):
        return SpectrumCompare.color(self, role)

    def _cursor(self, cr, left, pw, y, h, dur):
        """Real playback position of the A/B player (both versions play in sync)."""
        if self.cursor is None or dur <= 0:
            return
        x = left + min(1.0, max(0.0, self.cursor / dur)) * pw
        rgb = self.color(self.active or "after")
        cr.set_source_rgba(*rgb, 0.95)
        cr.set_line_width(1.5)
        cr.move_to(x + 0.5, y)
        cr.line_to(x + 0.5, y + h)
        cr.stroke()

    def _t_axis(self, cr, left, pw, y, h, dur):
        step = next(s for s in (5, 10, 15, 30, 60, 120, 300, 600) if dur / s <= 8) if dur > 0 else 1
        t = 0.0
        while t <= dur + 1e-6:
            x = left + t / max(dur, 1e-6) * pw
            self._fg(cr, 0.06)
            cr.move_to(x + 0.5, y)
            cr.line_to(x + 0.5, y + h)
            cr.stroke()
            self._text(cr, min(max(x, left + 10), left + pw - 10), y + h + 13, _fmt_t(t), 9, "center", 0.55)
            t += step


class WaveCompare(_TimeChart):
    """Before and After in two lanes, one amplitude scale (linear, 1.0 = 0 dBFS); flat tops at full scale red."""
    def __init__(self):
        super().__init__(170)

    def _draw(self, _area, cr, w, h):
        left, right, top, bottom = 44, 12, 8, 20
        sers = [s for s in self.series if self.visible.get(s["role"], True)]
        pw = w - left - right
        if pw < 60 or not sers:
            return
        dur = max(s["seconds"] for s in self.series) or 1.0
        lane_h = (h - top - bottom - 8 * (len(sers) - 1)) / len(sers)
        for i, s in enumerate(sers):
            y0 = top + i * (lane_h + 8)
            mid, amp = y0 + lane_h / 2, lane_h / 2 - 2
            self._fg(cr, 0.04)
            cr.rectangle(left, y0, pw, lane_h)
            cr.fill()
            for db, a_ in ((0, 1.0), (-6, 0.5012)):
                for sg in (1, -1):
                    self._fg(cr, 0.16 if db == 0 else 0.07)
                    cr.move_to(left, mid - sg * a_ * amp + 0.5)
                    cr.line_to(left + pw, mid - sg * a_ * amp + 0.5)
                    cr.stroke()
                self._text(cr, left - 6, mid - a_ * amp + 4, f"{db:d}" if db else "0 dB", 8, "right", 0.5)
            rgb = self.color(s["role"])
            n = len(s["max"])
            span = s["seconds"] / dur * pw
            cr.set_source_rgba(*rgb, 0.85)
            for j in range(n):                                   # one column per stored envelope column
                x = left + j / max(n, 1) * span
                hi, lo = s["max"][j] or 0.0, s["min"][j] or 0.0
                cr.rectangle(x, mid - min(1.0, hi) * amp, max(1.0, span / n), max(1.0, (min(1.0, hi) - max(-1.0, lo)) * amp))
            cr.fill()
            cr.set_source_rgba(*[min(1, c * 0.55 + 0.45) for c in rgb], 0.9)        # RMS core
            for j in range(n):
                x = left + j / max(n, 1) * span
                r = s["rms"][j] or 0.0
                cr.rectangle(x, mid - min(1.0, r) * amp, max(1.0, span / n), max(1.0, 2 * min(1.0, r) * amp))
            cr.fill()
            cr.set_source_rgba(0.9, 0.25, 0.25, 0.95)            # samples at (or over) full scale
            for j in range(n):
                if max(abs(s["max"][j] or 0), abs(s["min"][j] or 0)) >= 0.999:
                    x = left + j / max(n, 1) * span
                    cr.rectangle(x, y0, max(1.5, span / n), 3)
            cr.fill()
            heard = self.active == s["role"]
            if heard:                                            # the version you are listening to
                cr.set_source_rgba(*rgb, 0.9)
                cr.set_line_width(2)
                cr.rectangle(left + 1, y0 + 1, pw - 2, lane_h - 2)
                cr.stroke()
            self._text(cr, left + 6, y0 + 12, ("▶ " if heard else "") + s["label"], 9, "left",
                       0.95 if heard or self.active is None else 0.55, bold=True)
        self._t_axis(cr, left, pw, top, h - top - bottom, dur)
        self._cursor(cr, left, pw, top, h - top - bottom, dur)


class LevelTime(_TimeChart):
    """Short-term loudness (3 s window) over time, Before vs After, one fixed LUFS scale."""
    def __init__(self):
        super().__init__(150)

    def _draw(self, _area, cr, w, h):
        left, right, top, bottom = 44, 12, 10, 20
        pw, ph = w - left - right, h - top - bottom
        if pw < 60 or not self.series:
            return
        dur = max(s["seconds"] for s in self.series) or 1.0
        hi, lo = 0.0, -48.0

        def Y(v):
            return top + (hi - max(lo, min(hi, v))) / (hi - lo) * ph
        for v in range(0, -49, -12):
            self._fg(cr, 0.08)
            cr.move_to(left, Y(v) + 0.5)
            cr.line_to(left + pw, Y(v) + 0.5)
            cr.stroke()
            self._text(cr, left - 6, Y(v) + 4, _minus(f"{v:d}"), 9, "right", 0.55)
        self._text(cr, left - 6, top - 1, "LUFS", 8, "right", 0.45)
        for s in self.series:
            if not self.visible.get(s["role"], True):
                continue
            rgb, hop = self.color(s["role"]), s["hop"]
            pts = [(left + min(dur, i * hop + 1.5) / dur * pw, Y(v))      # point = centre of its 3 s window
                   for i, v in enumerate(s["short"]) if v is not None and v > -69]
            if len(pts) > 1:
                cr.move_to(*pts[0])
                for p_ in pts[1:]:
                    cr.line_to(*p_)
                cr.set_source_rgba(*rgb, 0.95 if self.active in (None, s["role"]) else 0.4)
                cr.set_line_width(2.4 if self.active == s["role"] else 2.0 if s["role"] == "after" else 1.4)
                cr.stroke()
            cr.set_dash([4, 4])                                  # integrated level of the file
            cr.set_source_rgba(*rgb, 0.6)
            cr.set_line_width(1)
            cr.move_to(left, Y(s["integrated"]) + 0.5)
            cr.line_to(left + s["seconds"] / dur * pw, Y(s["integrated"]) + 0.5)
            cr.stroke()
            cr.set_dash([])
        self._t_axis(cr, left, pw, top, ph, dur)
        self._cursor(cr, left, pw, top, ph, dur)


class CorrTime(_TimeChart):
    """L/R correlation per second (−1 … +1); below 0 = channels in opposite phase (mono risk)."""
    def __init__(self):
        super().__init__(130)

    def _draw(self, _area, cr, w, h):
        left, right, top, bottom = 44, 12, 10, 20
        pw, ph = w - left - right, h - top - bottom
        sers = [s for s in self.series if not s["mono"]]
        if pw < 60 or not sers:
            return
        dur = max(s["seconds"] for s in self.series) or 1.0

        def Y(v):
            return top + (1.0 - max(-1.0, min(1.0, v))) / 2.0 * ph
        cr.set_source_rgba(0.9, 0.25, 0.25, 0.07)
        cr.rectangle(left, Y(0), pw, Y(-1) - Y(0))
        cr.fill()
        for v in (1.0, 0.5, 0.0, -0.5, -1.0):
            self._fg(cr, 0.2 if v == 0 else 0.07)
            cr.move_to(left, Y(v) + 0.5)
            cr.line_to(left + pw, Y(v) + 0.5)
            cr.stroke()
            self._text(cr, left - 6, Y(v) + 4, _minus(f"{v:+.1f}"), 9, "right", 0.55)
        for s in sers:
            if not self.visible.get(s["role"], True):
                continue
            rgb, hop = self.color(s["role"]), s["corr_hop"]
            pts = [(left + (i * hop + hop / 2) / dur * pw, Y(v)) for i, v in enumerate(s["corr"]) if v is not None]
            if len(pts) > 1:
                cr.move_to(*pts[0])
                for p_ in pts[1:]:
                    cr.line_to(*p_)
                cr.set_source_rgba(*rgb, 0.95 if self.active in (None, s["role"]) else 0.4)
                cr.set_line_width(2.2 if self.active == s["role"] else 1.8 if s["role"] == "after" else 1.3)
                cr.stroke()
        self._t_axis(cr, left, pw, top, ph, dur)
        self._cursor(cr, left, pw, top, ph, dur)


def series_of(p, role, label):
    f = p["facets"]
    st = f["stereo"]
    nc = len(st.get("corr", []))
    return dict(role=role, label=label, seconds=p.get("seconds", 0.0), min=f["wave"]["min"], max=f["wave"]["max"],
                rms=f["wave"].get("rms") or [0.0] * len(f["wave"]["min"]), short=f["loudness"]["short"],
                hop=f["loudness"]["hop"], integrated=f["loudness"]["integrated"], corr=st.get("corr", []),
                mono=bool(st.get("mono")), corr_hop=(p.get("seconds", 0.0) / nc) if nc else 1.0)

def _measure(paths):
    """Worker thread: MaterialProfile per path (cache first). -> {role: profile | Exception}."""
    from ..engine.intel import profile as P
    out = {}
    for role, path in paths.items():
        try:
            out[role] = P.cached(path) or P.load(path)
        except Exception as e:  # noqa: BLE001  (unreadable file – shown as a note, never crashes the report)
            out[role] = e
    return out


def _num(v, fmt, unit=""):
    return "—" if v is None else _minus(format(v, fmt)).replace(".", ",") + unit


ROWS = {  # key -> (i18n label, format, unit)
    "lufs": ("ch_m_lufs", ".1f", " LUFS"), "tp": ("ch_m_tp", ".1f", " dBTP"), "lra": ("ch_m_lra", ".1f", " LU"),
    "crest": ("ch_m_crest", ".1f", " dB"), "width": ("ch_m_width", ".0f", " %"), "corr": ("ch_m_corr", "+.2f", ""),
    "corr_min": ("ch_m_corr_min", "+.2f", ""), "mono_loss": ("ch_m_monoloss", ".1f", " dB"),
}


class ChartsPanel(Gtk.Box):
    """„Pokaż wykresy” + collapsible panel. charts: dict(before=path, after=path|None, ref=path|None, labels,
    target=dict(lufs, tp) | None – the export target, shown apart from the measured level)."""

    def __init__(self, charts, embedded=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.charts, self._loaded, self._gen = charts, False, 0
        self.player, self._timer, self._side_map = None, 0, {"a": "before", "b": "after"}
        self.btn = Gtk.ToggleButton(halign=Gtk.Align.START)
        bc = Gtk.Box(spacing=6)
        bc.append(Gtk.Image(icon_name="utilities-system-monitor-symbolic"))
        self.btn_lbl = Gtk.Label(label=tr("ch_show"))
        bc.append(self.btn_lbl)
        self.btn.set_child(bc)
        self.btn.connect("toggled", self._toggled)
        self.append(self.btn)
        self.rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("card")
        card.add_css_class("sr-card")
        self.listen_lbl = Gtk.Label(xalign=0, visible=False)     # „Słuchasz: …” – only when bound to a player
        self.listen_lbl.add_css_class("heading")
        card.append(self.listen_lbl)
        self.pos_note = Gtk.Label(label=tr("ch_ab_avg"), xalign=0, wrap=True, visible=False)
        self.pos_note.add_css_class("caption")
        self.pos_note.add_css_class("dim-label")
        card.append(self.pos_note)
        # main view: the spectrum (always shown when the panel is open)
        hl = Gtk.Label(label=tr("ch_tab_spectrum_t"), xalign=0, wrap=True)
        hl.add_css_class("heading")
        card.append(hl)
        self.spinner = Gtk.Spinner(spinning=False)
        self.meas_lbl = Gtk.Label(xalign=0, wrap=True, hexpand=True)
        self.meas_lbl.add_css_class("caption")
        self.meas_box = Gtk.Box(spacing=8, visible=False)
        self.meas_box.append(self.spinner)
        self.meas_box.append(self.meas_lbl)
        card.append(self.meas_box)
        self.spec, self.wave, self.level, self.corr = SpectrumCompare(), WaveCompare(), LevelTime(), CorrTime()
        for c in (self.wave, self.level, self.corr):
            c.visible = self.spec.visible                 # one legend switches the curves on every chart
        card.append(self.spec)
        self.legend = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.CENTER,
                                  column_spacing=14, row_spacing=2, max_children_per_line=3, homogeneous=False)
        card.append(self.legend)
        self.notes = Gtk.Label(xalign=0, wrap=True)
        self.notes.add_css_class("caption")
        self.notes.add_css_class("dim-label")
        card.append(self.notes)
        # extra views: small buttons, one compact view at a time, click again = close
        more = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=4,
                           max_children_per_line=2, homogeneous=False)
        ml = Gtk.Label(label=tr("ch_more"), xalign=0, valign=Gtk.Align.CENTER)
        ml.add_css_class("caption")
        ml.add_css_class("dim-label")
        more.append(ml)
        bx = Gtk.Box(spacing=0)
        bx.add_css_class("linked")
        more.append(bx)
        card.append(more)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, vhomogeneous=False)
        self.extra_rev = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, child=self.stack)
        card.append(self.extra_rev)
        self.pages, self.view_btns = {}, {}
        for key, title, widgets in (("wave", "ch_tab_wave", [self.wave]), ("dynamics", "ch_tab_dynamics", [self.level]),
                                    ("stereo", "ch_tab_stereo", [self.corr]), ("loudness", "ch_tab_loudness", [])):
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_top=4)
            hh = Gtk.Label(label=tr(title + "_t"), xalign=0, wrap=True)
            hh.add_css_class("caption-heading")
            page.append(hh)
            for wd in widgets:
                page.append(wd)
            extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            page.append(extra)
            note = Gtk.Label(label=tr({"wave": "ch_note_wave", "dynamics": "ch_note_dyn", "stereo": "ch_note_stereo",
                                       "loudness": "ch_note_loud"}[key]), xalign=0, wrap=True)
            note.add_css_class("caption")
            note.add_css_class("dim-label")
            page.append(note)
            self.pages[key] = extra
            self.stack.add_named(page, key)
            tb = Gtk.ToggleButton(label=tr(title))
            tb.add_css_class("small-button")
            tb.connect("toggled", self._view, key)
            bx.append(tb)
            self.view_btns[key] = tb
        self.rev.set_child(card)
        self.append(self.rev)
        self._curves, self._m, self._errs = [], {}, []
        if embedded:
            self.btn.set_visible(False)
        self.connect("unrealize", lambda *_: self.unbind())      # window closed / widget removed
        self.connect("destroy", lambda *_: self.unbind())

    def _view(self, b, key):
        """One extra view at a time; clicking the open one again closes it (the spectrum stays the main view)."""
        if getattr(self, "_sync", False):
            return
        self._sync = True
        if b.get_active():
            for k, t in self.view_btns.items():
                if k != key:
                    t.set_active(False)
            self.stack.set_visible_child_name(key)
            self.extra_rev.set_reveal_child(True)
        else:
            self.extra_rev.set_reveal_child(False)
        self._sync = False

    def show_view(self, key):
        """Opens one extra view (tests / callers). None closes the extra area."""
        for k, t in self.view_btns.items():
            t.set_active(k == key)
        if key is None:
            self.extra_rev.set_reveal_child(False)

    def _toggled(self, b):
        on = b.get_active()
        self.btn_lbl.set_label(tr("ch_hide") if on else tr("ch_show"))
        self.rev.set_reveal_child(on)
        if on and not self._loaded:
            self._load()

    def reveal(self, on):
        """Embedded use (A/B „Wykres”): show / hide without the panel's own button."""
        self.btn.set_active(on)

    def set_sources(self, charts):
        """Another song in the same player: drop the old curves at once (never show the previous file's data)
        and measure the new pair (cache first)."""
        if charts == self.charts:
            return
        self.charts, self._loaded = charts, False
        self._gen += 1
        self._curves, self._m, self._errs = [], {}, []
        self.spec.set_curves([])
        for c in (self.wave, self.level, self.corr):
            c.set_series([])
        self._legend([])
        if self.rev.get_reveal_child():
            self._load()

    def bind_player(self, player, side_map=None):
        """Follow a real A/B player: which version is heard (player.side) and the playback position
        (player.position(), GStreamer). Polled every 100 ms only while the panel is open."""
        self.player = player
        if side_map:
            self._side_map = side_map
        self.listen_lbl.set_visible(True)
        self.pos_note.set_visible(True)
        if not self._timer:
            self._timer = GLib.timeout_add(100, self._tick)
        app = Gtk.Application.get_default() if hasattr(Gtk.Application, "get_default") else None
        if app is None:
            from gi.repository import Gio
            app = Gio.Application.get_default()
        if app is not None and not getattr(self, "_app_sig", 0):
            self._app, self._app_sig = app, app.connect("shutdown", lambda *_: self.unbind())   # app closed
        self._tick()

    def unbind(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self.player = None
        if getattr(self, "_app_sig", 0):
            try:
                self._app.disconnect(self._app_sig)
            except Exception:  # noqa: BLE001
                pass
            self._app_sig = 0

    def _tick(self):
        p = self.player
        if p is None:                                        # unbound (unrealize / destroy / unbind)
            self._timer = 0
            return False
        try:
            return self._follow(p)
        except Exception as e:  # noqa: BLE001  (player error) – stop following, never leave a timer running
            from .. import log as L
            L.log(f"charts: A/B follow stopped ({e!r})", "warn", tag="charts")
            self._timer = 0
            self.player = None
            for c in (self.wave, self.level, self.corr):
                c.cursor = None
                c.queue_draw()
            self.listen_lbl.set_label(tr("ch_ab_lost"))
            return False

    def _follow(self, p):
        root = self.get_root()
        if not self.rev.get_reveal_child() or root is None or not root.get_visible():   # closed / hidden window
            return True
        pp = getattr(p, "paths", None)                    # the player switched to another pair -> follow it
        if pp and (pp[0], pp[1]) != (self.charts.get("before"), self.charts.get("after")):
            self.set_sources(dict(self.charts, before=pp[0], after=pp[1]))
        role = self._side_map.get(getattr(p, "side", "b"), "after")
        if role not in self._m:                           # e.g. no After file – nothing to emphasise
            role = None
        pos = p.position() if getattr(p, "pipe", None) else None
        changed = role != self.spec.active
        for c in (self.spec, self.wave, self.level, self.corr):
            c.active = role
        for c in (self.wave, self.level, self.corr):
            if c.cursor != pos:
                c.cursor = pos
                c.queue_draw()
        if changed:
            self.spec.queue_draw()
            labels = self._labels()
            state = tr("ch_ab_playing") if getattr(p, "playing", False) else tr("ch_ab_paused")
            self.listen_lbl.set_label(tr("ch_ab_heard", name=labels.get(role, "—") if role else "—", state=state))
        else:
            state = tr("ch_ab_playing") if getattr(p, "playing", False) else tr("ch_ab_paused")
            labels = self._labels()
            txt = tr("ch_ab_heard", name=labels.get(role, "—") if role else "—", state=state)
            if self.listen_lbl.get_label() != txt:
                self.listen_lbl.set_label(txt)
        return True

    def _load(self):
        self._loaded = True
        paths = {r: self.charts[r] for r in ROLES if self.charts.get(r)}
        self.spinner.set_spinning(True)
        from ..engine.intel import profile as P
        import os as _os
        new = [_os.path.basename(p) for p in paths.values() if P.cached(p) is None]
        self.meas_lbl.set_label(tr("ch_measuring_first", names=", ".join(new)) if new else tr("ch_measuring"))
        self.meas_box.set_visible(True)
        self.notes.set_label("")
        gen = self._gen

        def work():
            res = _measure(paths)
            GLib.idle_add(self._done, res, gen)
        threading.Thread(target=work, daemon=True).start()

    def _labels(self):
        return {"before": self.charts.get("before_label") or tr("rp_before"),
                "after": self.charts.get("after_label") or tr("rp_after"),
                "ref": self.charts.get("ref_label") or tr("ch_ref")}

    def _done(self, res, gen=None):
        if gen is not None and gen != self._gen:          # result of a song that is no longer selected
            return False
        self.spinner.set_spinning(False)
        self.meas_box.set_visible(False)
        labels = self._labels()
        curves, series, errs, m = [], [], [], {}
        for role in ROLES:
            p = res.get(role)
            if p is None:
                continue
            if isinstance(p, Exception):
                errs.append(labels[role])
                continue
            curves.append(curve_from_profile(p, role, labels[role]))
            m[role] = metrics_of(p)
            if role != "ref":                                # time charts: only the processed material
                series.append(series_of(p, role, labels[role]))
        self._curves, self._m, self._errs = curves, m, errs
        self.spec.set_curves(curves)
        for c in (self.wave, self.level, self.corr):
            c.set_series(series)
        self._legend(curves)
        self._fill_dynamics()
        self._fill_stereo(series)
        self._fill_loudness()
        self._notes()
        return False

    def _legend(self, curves):
        self.legend.remove_all()
        for c in curves:
            cb = Gtk.CheckButton(active=self.spec.visible.get(c["role"], True))
            row = Gtk.Box(spacing=6)
            sw = Gtk.DrawingArea(content_width=18, content_height=4, valign=Gtk.Align.CENTER)
            rgb, dash = self.spec.color(c["role"]), c["role"] == "ref"
            sw.set_draw_func(lambda _a, cr, w, h, rgb=rgb, dash=dash: (cr.set_source_rgba(*rgb, 1), cr.set_line_width(3),
                                                                       cr.set_dash([4, 3]) if dash else None,
                                                                       cr.move_to(0, h / 2), cr.line_to(w, h / 2),
                                                                       cr.stroke()))
            row.append(sw)
            row.append(Gtk.Label(label=c["label"]))
            cb.set_child(row)
            cb.connect("toggled", self._vis, c["role"])
            self.legend.append(cb)

    def _vis(self, b, role):
        self.spec.visible[role] = b.get_active()
        for c in (self.spec, self.wave, self.level, self.corr):
            c.queue_draw()

    def _grid(self, keys, roles=("before", "after")):
        """Measured values table: metric | Before | After | change (After − Before)."""
        g = Gtk.Grid(column_spacing=12, row_spacing=3, halign=Gtk.Align.START)
        labels = self._labels()
        have = [r for r in roles if r in self._m]
        for j, r in enumerate(have):
            h = Gtk.Label(label=labels[r], xalign=1)
            h.add_css_class("caption-heading")
            g.attach(h, j + 1, 0, 1, 1)
        both = "before" in self._m and "after" in self._m
        if both:
            h = Gtk.Label(label=tr("ch_delta"), xalign=1)
            h.add_css_class("caption-heading")
            g.attach(h, len(have) + 1, 0, 1, 1)
        for i, k in enumerate(keys, start=1):
            lab, fmt, unit = ROWS[k]
            a = Gtk.Label(label=tr(lab), xalign=0, wrap=True, max_width_chars=24)
            a.add_css_class("caption")
            g.attach(a, 0, i, 1, 1)
            for j, r in enumerate(have):
                v = Gtk.Label(label=_num(self._m[r].get(k), fmt, unit), xalign=1)
                v.add_css_class("caption")
                v.add_css_class("numeric")
                g.attach(v, j + 1, i, 1, 1)
            if both:
                b_, a_ = self._m["before"].get(k), self._m["after"].get(k)
                d = Gtk.Label(label="—" if b_ is None or a_ is None else _num(a_ - b_, "+.0f" if k == "width" else "+.2f" if "corr" in k else "+.1f"),
                              xalign=1)
                d.add_css_class("caption")
                d.add_css_class("dim-label")
                g.attach(d, len(have) + 1, i, 1, 1)
        return g

    @staticmethod
    def _clear(box):
        while (c := box.get_first_child()) is not None:
            box.remove(c)

    def _line(self, box, text, cls="dim-label"):
        lb = Gtk.Label(label=text, xalign=0, wrap=True)
        lb.add_css_class("caption")
        if cls:
            lb.add_css_class(cls)
        box.append(lb)

    def _fill_dynamics(self):
        box = self.pages["dynamics"]
        self._clear(box)
        if not self._m:
            return
        box.append(self._grid(["lufs", "lra", "crest"]))
        if "before" in self._m and "after" in self._m:
            v = dynamics_verdict(self._m["before"], self._m["after"])
            if v:
                self._line(box, tr(v), None)

    def _fill_stereo(self, series):
        box = self.pages["stereo"]
        self._clear(box)
        if not self._m:
            return
        mono = all(self._m[r]["mono"] for r in self._m if r != "ref")
        self.view_btns["stereo"].set_visible(not mono)          # stereo view only for stereo material
        if mono:
            return
        box.append(self._grid(["width", "corr", "corr_min", "mono_loss"]))
        labels = self._labels()
        for r in ("before", "after"):
            if r in self._m:
                for key, val in stereo_warnings(self._m[r]):
                    self._line(box, "⚠ " + labels[r] + ": " + tr(key, v=_num(val, "+.2f" if "corr" in key else ".1f")),
                               "warning")

    def _fill_loudness(self):
        box = self.pages["loudness"]
        self._clear(box)
        if not self._m:
            return
        box.append(self._grid(["lufs", "tp", "lra"], roles=("before", "after", "ref")))
        t = self.charts.get("target")
        if t:                                               # export target – a setting, not a measurement
            card = Gtk.Box(spacing=12)
            card.add_css_class("card")
            card.add_css_class("sr-card")
            self._line(card, tr("ch_target", lufs=_num(t.get("lufs"), ".1f", " LUFS"),
                                tp=_num(t.get("tp"), ".1f", " dBTP")), None)
            box.append(card)

    def _notes(self):
        curves = self._curves
        if not curves:
            keys = ["ch_no_data"] if self._loaded and not self.spinner.get_spinning() else []
        else:
            keys = notes_for(curves)
        if self.charts.get("mix"):
            keys = ["ch_note_mix"] + keys
        notes = [tr(k) for k in keys]
        if self._errs:
            notes.insert(0, tr("ch_err", names=", ".join(self._errs)))
        self.notes.set_label("\n".join("• " + n for n in notes))
