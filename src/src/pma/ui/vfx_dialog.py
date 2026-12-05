"""1.2.0 Vocal Effects: one parameter dialog for every effect (engine/vfx.py, edit op "fx").
New effect -> on the timeline selection (every selected vocal track / clip) or on the whole vocal of the selected
track; edit mode -> one existing effect (by id): parameters, on / off, remove. Preview renders a cache file only."""
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from ..engine import vfx as VFX  # noqa: E402
from ..engine import vocal as V  # noqa: E402
from ..i18n import tr  # noqa: E402
from .. import log as L  # noqa: E402

from concurrent.futures import ThreadPoolExecutor  # noqa: E402

_PREVIEW_EX = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vfx-preview")

# slider params per effect: (key, step, unit)
SLIDERS = {
    "echo": [("time_ms", 5, "ms"), ("feedback", 0.01, "%"), ("tone_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "tape_echo": [("time_ms", 5, "ms"), ("feedback", 0.01, "%"), ("wow", 0.01, "%"), ("drive", 0.01, "%"),
                  ("tone_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "reverb": [("size_s", 0.1, "s"), ("predelay_ms", 1, "ms"), ("damp_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "reverse_reverb": [("size_s", 0.1, "s"), ("damp_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "distortion": [("drive", 0.01, "%"), ("tone_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "lofi": [("bits", 1, "bit"), ("rate_hz", 100, "Hz"), ("mix", 0.01, "%")],
    "pitch": [("semitones", 1, "st"), ("mix", 0.01, "%")],
    "doubler": [("voices", 1, ""), ("detune_cents", 1, "ct"), ("delay_ms", 1, "ms"), ("width", 0.01, "%"),
                ("mix", 0.01, "%")],
    "stutter": [("slice_ms", 5, "ms"), ("repeats", 1, "×"), ("gate", 0.01, "%"), ("mix", 0.01, "%")],
    "telephone": [("low_hz", 10, "Hz"), ("high_hz", 50, "Hz"), ("drive", 0.01, "%"), ("mix", 0.01, "%")],
}
ICONS = {"echo": "media-playlist-repeat-symbolic", "reverb": "weather-fog-symbolic",
         "telephone": "call-start-symbolic", "distortion": "dialog-warning-symbolic",
         "tape_echo": "media-tape-symbolic", "reverse_reverb": "media-seek-backward-symbolic",
         "lofi": "audio-x-generic-symbolic", "pitch": "go-up-symbolic", "doubler": "edit-copy-symbolic",
         "stutter": "view-more-horizontal-symbolic"}


def fmt(v, unit):
    if unit == "%":
        return f"{v * 100:.0f} %"
    if unit == "st":
        return f"{v:+.0f} st"
    if unit == "s":
        return f"{v:.1f} s"
    return f"{v:g} {unit}".strip()


def label(op):
    """'Echo · 0:12.3–0:13.0' / 'Reverb · cały wokal' (+ off)."""
    rng = tr("vfx_whole") if op[2] is None else f"{op[1]:.1f}–{op[2]:.1f} s"
    return f"{tr('vfx_' + op[3])} · {rng}" + ("" if op[4].get("on", True) else f" ({tr('vfx_off')})")


def open_dialog(page, kind=None, edit=None):
    """page: VocalPage. kind: new effect; edit: (track/clip, fx_id). Returns the state dict (tests) or None."""
    if edit:
        t, fx_id = edit
        i = VFX.find(t.ops, fx_id)
        if i < 0:
            return None
        cur = t.ops[i]
        kind = cur[3]
        params = dict(cur[4])
        items, whole_t = [(t, cur[1], cur[2])], t
        scope0 = "edit"
    else:
        items, _span = page._sel_tracks()
        items = [it for it in items if it[0] is not page.backing and it[2] - it[1] >= 0.02]
        sel = page.timeline.selected
        whole_t = sel if sel in page._all() else None
        if not items and (whole_t is None or kind in VFX.NEEDS_RANGE):
            page.win.toast(tr("vfx_need_sel" if kind in VFX.NEEDS_RANGE or whole_t is None else "vfx_need_track"))
            return None
        params = dict(VFX.DEFAULTS[kind])
        scope0 = "sel" if items else "whole"
    d = Adw.Dialog(title=tr("vfx_" + kind), content_width=520)
    tv = Adw.ToolbarView()
    hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
    cancel = Gtk.Button(label=tr("cancel"))
    ok = Gtk.Button(label=tr("vfx_apply"), css_classes=["suggested-action"])
    hb.pack_start(cancel)
    hb.pack_end(ok)
    tv.add_top_bar(hb)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    for mm in ("top", "bottom", "start", "end"):
        getattr(body, f"set_margin_{mm}")(14)
    top = Gtk.Box(spacing=10)
    prev_btn = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                          css_classes=["circular", "suggested-action"], tooltip_text=tr("vfx_preview"))
    info = Gtk.Label(xalign=0, hexpand=True, wrap=True, ellipsize=Pango.EllipsizeMode.NONE)
    info.add_css_class("dim-label")
    info.add_css_class("caption")
    rst = Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER, tooltip_text=tr("mk_reset"),
                     css_classes=["flat"])
    for w in (prev_btn, info, rst):
        top.append(w)
    body.append(top)
    # scope: selection / whole vocal (new effect only)
    sc_sel = Gtk.CheckButton(label=tr("vfx_scope_sel", n=len(items),
                                      d=f"{max((b - a for _t, a, b in items), default=0):.1f}"))
    sc_whole = Gtk.CheckButton(label=tr("vfx_scope_whole", name=os.path.basename(whole_t.path) if whole_t else "–"),
                               group=sc_sel)
    if scope0 != "edit":
        sc_sel.set_sensitive(bool(items))
        sc_whole.set_sensitive(whole_t is not None and kind not in VFX.NEEDS_RANGE)
        (sc_sel if scope0 == "sel" else sc_whole).set_active(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.append(sc_sel)
        box.append(sc_whole)
        body.append(box)
    grid = Gtk.Grid(column_spacing=8, row_spacing=2, css_classes=["card"])
    for mm in ("top", "bottom"):
        getattr(grid, f"set_margin_{mm}")(0)
    scales = {}
    for r, (k, step, unit) in enumerate(SLIDERS[kind]):
        lo, hi = VFX.LIMITS[k]
        name = Gtk.Label(label=tr("vfx_p_" + k), xalign=0, width_chars=14, margin_start=12,
                         ellipsize=Pango.EllipsizeMode.END)
        name.add_css_class("caption")
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, step)
        s.set_draw_value(False)
        s.set_hexpand(True)
        s.set_value(params[k])
        val = Gtk.Label(xalign=1, width_chars=8, margin_end=12)
        val.add_css_class("caption")
        val.add_css_class("numeric")
        val.set_text(fmt(params[k], unit))
        s.connect("value-changed", lambda s_, val=val, unit=unit: val.set_text(fmt(s_.get_value(), unit)))
        grid.attach(name, 0, r, 1, 1)
        grid.attach(s, 1, r, 1, 1)
        grid.attach(val, 2, r, 1, 1)
        scales[k] = s
    body.append(grid)
    switches = {}
    lb = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
    if kind == "echo":
        switches["pingpong"] = Adw.SwitchRow(title=tr("vfx_p_pingpong"), active=params["pingpong"])
    if kind in VFX.TIME_KINDS:
        switches["preset_fx"] = Adw.SwitchRow(title=tr("vfx_p_duck"), subtitle=tr("vfx_p_duck_d"),
                                              active=params["preset_fx"] == "duck")
    if edit:
        switches["on"] = Adw.SwitchRow(title=tr("vfx_on"), active=params.get("on", True))
    for w in switches.values():
        lb.append(w)
    if switches:
        body.append(lb)
    rm = None
    if edit:
        rm = Gtk.Button(label=tr("vfx_remove"), css_classes=["destructive-action"], halign=Gtk.Align.START)
        body.append(rm)
    tv.set_content(body)
    d.set_child(tv)

    def values():
        v = {k: s.get_value() for k, s in scales.items()}
        if "pingpong" in switches:
            v["pingpong"] = switches["pingpong"].get_active()
        if "preset_fx" in switches:
            v["preset_fx"] = "duck" if switches["preset_fx"].get_active() else "keep"
        if "on" in switches:
            v["on"] = switches["on"].get_active()
        return VFX.norm_params(kind, v)

    def target():
        """(object, a, b) of the first target – used by the preview."""
        if edit:
            return items[0]
        if sc_whole.get_active():
            return whole_t, 0.0, None
        return items[0]

    def info_text():
        o, a, b = target()
        where = tr("vfx_whole") if b is None else f"{a:.1f}–{b:.1f} s"
        info.set_text(f"{os.path.basename(o.path)} · {where}" + (f" · {tr('vfx_prev_first')}"
                                                                   if not edit and sc_sel.get_active() and len(items) > 1 else ""))
    info_text()
    sc_sel.connect("toggled", lambda *_: info_text())

    from gi.repository import Gst
    player = {"p": None, "path": None}

    def stop_preview():
        if player["p"] is not None:
            player["p"].set_state(Gst.State.NULL)
            player["p"] = None
        prev_btn.set_icon_name("media-playback-start-symbolic")

    def preview(*_):
        if player["p"] is not None:
            return stop_preview()
        o, a, b = target()
        if o.raw is None:
            page.win.toast(tr("vfx_not_ready"))
            return
        if page.mixer.playing:
            page.mixer.pause()
        op = VFX.make_op(kind, a, b, values(), edit[1] if edit else "preview")
        ops = [list(x) for x in o.ops]                     # a COPY – the project stays as it is
        j = VFX.find(ops, op[5]) if edit else -1
        if j >= 0:
            ops[j] = op
        else:
            ops.append(op)
        sources = {x.path: x.raw for x in page.tracks if x.raw}
        prev_btn.set_sensitive(False)
        info.set_text(tr("rendering"))

        def got(f):
            prev_btn.set_sensitive(True)
            info_text()
            try:
                path = f.result()
            except Exception as e:  # noqa: BLE001
                info.set_text(str(e)[:80])
                return False
            player["path"] = path
            if os.environ.get("PMA_FAKESINK"):              # tests: no audio device
                return False
            pb = Gst.ElementFactory.make("playbin", None)
            pb.set_property("uri", Gio.File.new_for_path(path).get_uri())
            bus = pb.get_bus()
            bus.add_signal_watch()
            bus.connect("message::eos", lambda *_: stop_preview())
            pb.set_state(Gst.State.PLAYING)
            player["p"] = pb
            prev_btn.set_icon_name("media-playback-stop-symbolic")
            return False
        # 1.2.1: own thread – not queued behind the project's renders in the shared process pool
        _PREVIEW_EX.submit(V.render_fx_preview, *o.raw, ops, sources, op, o.fx).add_done_callback(
            lambda f: GLib.idle_add(got, f))

    def reset(*_):
        base = VFX.DEFAULTS[kind]
        for k, s in scales.items():
            s.set_value(base[k])
        for k, w in switches.items():
            w.set_active(base[k] == "duck" if k == "preset_fx" else bool(base[k]))

    def apply(*_):
        v = values()
        stop_preview()
        d.close()
        if edit:
            changed = page.fx_edit(edit[0], edit[1], v)
            page.win.toast(tr("vfx_edited" if changed else "vfx_nochange"))
            return
        if sc_whole.get_active():
            ids = [page.fx_add(whole_t, kind, v)]
        else:
            ids = page.fx_apply_selection(kind, v)
        ids = [i for i in ids if i]
        L.log(f"efekt {kind}: {len(ids)}×", tag="ui")
        page.win.toast(tr("vfx_added", name=tr("vfx_" + kind), n=len(ids)))

    def remove(*_):
        stop_preview()
        d.close()
        page.fx_remove(edit[0], edit[1])
        page.win.toast(tr("vfx_removed"))

    prev_btn.connect("clicked", preview)
    rst.connect("clicked", reset)
    ok.connect("clicked", apply)
    cancel.connect("clicked", lambda *_: d.close())
    if rm:
        rm.connect("clicked", remove)
    d.connect("closed", lambda *_: stop_preview())
    d.present(page.win)
    st = dict(d=d, scales=scales, switches=switches, apply=apply, preview=preview, reset=reset, remove=remove,
              cancel=lambda: d.close(), player=player, sc_sel=sc_sel, sc_whole=sc_whole, values=values, kind=kind)
    page._vfx_dlg = st
    return st
