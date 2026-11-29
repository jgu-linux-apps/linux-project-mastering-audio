"""Smart Batch window (Vocals): pick files (or take the project's vocals) -> Start -> queue -> results + report.
No parameters besides one switch (Smart Cleanup & Repair) and the output folder."""
import os
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from ..engine import batch as B  # noqa: E402
from .abplayer import ABPlayer  # noqa: E402
from ..engine import jobs as J  # noqa: E402
from ..i18n import tr  # noqa: E402
from .. import log as L  # noqa: E402

AUDIO = ("*.wav", "*.flac", "*.mp3", "*.ogg", "*.m4a", "*.aif", "*.aiff", "*.opus")
ICON = {"wait": "content-loading-symbolic", "run": "emblem-synchronizing-symbolic", "ok": "emblem-ok-symbolic",
        "skipped": "action-unavailable-symbolic", "error": "dialog-error-symbolic",
        "cancelled": "process-stop-symbolic"}


def est_mb(path):
    """Szacowana pamięć renderu jednego pliku (MB): ~4 MB na sekundę stereo 48 kHz + zapas."""
    try:
        import soundfile as sf
        i = sf.info(path)
        sec = i.frames / i.samplerate * (i.samplerate / 48000)
    except Exception:  # noqa: BLE001 – MP3 itp.: z rozmiaru pliku (~128–320 kbit/s)
        try:
            sec = os.path.getsize(path) / 24000
        except OSError:
            sec = 0
    return int(200 + 4.2 * sec)


class BatchDialog(Adw.Window):
    def __init__(self, page):
        super().__init__(transient_for=page.win, modal=True, title=tr("sb_title"), default_width=760,
                         default_height=640)
        self.page, self.ex = page, page.ex
        self.items = []             # dict(path, preset=None|track preset, manual, status, row, icon, sub)
        self.out_dir = None
        self.running = self.cancelled = False
        self.results = []
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar()
        self.start_btn = Gtk.Button(label=tr("sb_start"), sensitive=False)
        self.start_btn.add_css_class("suggested-action")
        self.start_btn.connect("clicked", lambda *_: self.start())
        hb.pack_end(self.start_btn)
        self.accept_btn = Gtk.Button(label=tr("sb_accept"), sensitive=False, tooltip_text=tr("sb_accept_d"))
        self.accept_btn.add_css_class("suggested-action")
        self.accept_btn.connect("clicked", lambda *_: self.accept())
        hb.pack_end(self.accept_btn)
        self.stop_btn = Gtk.Button(label=tr("sb_stop"), visible=False)
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.connect("clicked", lambda *_: self.stop())
        hb.pack_end(self.stop_btn)
        tv.add_top_bar(hb)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(18)
        intro = Gtk.Label(label=tr("sb_intro"), wrap=True, xalign=0)
        intro.add_css_class("dim-label")
        box.append(intro)
        g = Adw.PreferencesGroup()
        src = Adw.ActionRow(title=tr("sb_sources"))
        bf = Gtk.Button(label=tr("sb_pick") + "…", valign=Gtk.Align.CENTER)
        bf.connect("clicked", lambda *_: self.pick_files())
        bt = Gtk.Button(label=tr("sb_tracks"), valign=Gtk.Align.CENTER, sensitive=bool(page.tracks))
        bt.connect("clicked", lambda *_: self.add_tracks())
        self.clear_btn = Gtk.Button(icon_name="edit-clear-all-symbolic", tooltip_text=tr("sb_clear"),
                                    valign=Gtk.Align.CENTER, sensitive=False)
        self.clear_btn.connect("clicked", lambda *_: self.clear())
        for b in (bf, bt, self.clear_btn):
            src.add_suffix(b)
        g.add(src)
        self.clean_sw = Adw.SwitchRow(title=tr("sb_clean"), subtitle=tr("sb_clean_d"), active=True)
        g.add(self.clean_sw)
        self.out_row = Adw.ActionRow(title=tr("sb_out"), subtitle=tr("sb_out_auto"))
        bo = Gtk.Button(label=tr("sb_out_change") + "…", valign=Gtk.Align.CENTER)
        bo.connect("clicked", lambda *_: self.pick_out())
        self.out_row.add_suffix(bo)
        g.add(self.out_row)
        self.src_widgets = (bf, bt, self.clean_sw, bo)
        box.append(g)
        self.progress = Gtk.ProgressBar(show_text=True, visible=False)
        box.append(self.progress)
        self.list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.list.add_css_class("boxed-list")
        box.append(self.list)
        self.report = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, monospace=True, visible=False,
                                   top_margin=8, bottom_margin=8, left_margin=8, right_margin=8)
        box.append(self.report)
        rb = Gtk.Box(spacing=8)
        self.open_btn = Gtk.Button(label=tr("sb_open"), visible=False, halign=Gtk.Align.START)
        self.open_btn.connect("clicked", lambda *_: self.open_out())
        self.rep_btn = Gtk.Button(label=tr("rp_menu"), visible=False)
        self.rep_btn.connect("clicked", lambda *_: self.smart_report())
        rb.append(self.rep_btn)
        rb.append(self.open_btn)
        box.append(rb)
        tv.set_content(Gtk.ScrolledWindow(child=box, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        tv.add_bottom_bar(self._rv_chart_area())
        tv.add_bottom_bar(self._review_bar())
        self.set_content(tv)
        self.connect("close-request", self._on_close)

    # ------------------------------------------------------------------ odsłuch Przed / Po (cały utwór)
    def _review_bar(self):
        self.ab = ABPlayer(on_state=self._ab_sync)
        self.rv_item = None
        self._rv_seeking = False
        bar = Gtk.Box(spacing=8)
        for m in ("top", "bottom", "start", "end"):
            getattr(bar, f"set_margin_{m}")(10)
        self.rv_play = Gtk.Button(icon_name="media-playback-start-symbolic", tooltip_text=tr("dr_play"))
        self.rv_play.connect("clicked", lambda *_: self.ab.toggle())
        self.rv_a = Gtk.ToggleButton(label=tr("dr_before"))
        self.rv_b = Gtk.ToggleButton(label=tr("dr_after"), group=self.rv_a, active=True)
        self.rv_a.connect("toggled", lambda b: b.get_active() and self.ab.set_side("a"))
        self.rv_b.connect("toggled", lambda b: b.get_active() and self.ab.set_side("b"))
        sides = Gtk.Box()
        sides.add_css_class("linked")
        sides.append(self.rv_a)
        sides.append(self.rv_b)
        self.rv_pos = Gtk.Scale(hexpand=True, draw_value=False, adjustment=Gtk.Adjustment(upper=1, step_increment=1))
        self.rv_pos.connect("change-value", self._rv_seek)
        self.rv_time = Gtk.Label(label="0:00 / 0:00", width_chars=11)
        self.rv_time.add_css_class("numeric")
        self.rv_name = Gtk.Label(label=tr("sb_review_wait"), ellipsize=3, max_width_chars=34, xalign=0)
        self.rv_name.add_css_class("dim-label")
        self.rv_all = Gtk.Button(label=tr("sb_all"), tooltip_text=tr("sb_all_d"))
        self.rv_all.connect("clicked", lambda *_: self.review_all())
        self.rv_chart = Gtk.ToggleButton(tooltip_text=tr("ch_ab_tip"))            # 0.28: charts of the A/B pair
        wc = Gtk.Box(spacing=6)
        wc.append(Gtk.Image(icon_name="utilities-system-monitor-symbolic"))
        wc.append(Gtk.Label(label=tr("ch_ab_btn")))
        self.rv_chart.set_child(wc)
        self.rv_chart.connect("toggled", self._rv_chart_toggled)
        for w in (self.rv_play, sides, self.rv_pos, self.rv_time, self.rv_chart, self.rv_all, self.rv_name):
            bar.append(w)
        self.rv_bar = bar
        self._rv_enable(False)
        GLib.timeout_add(200, self._rv_tick)
        return bar

    def _rv_chart_area(self):
        """Empty revealer above the review bar; the charts panel is built on the first „Wykres” click."""
        self.rv_panel = None
        self.rv_chart_sc = Gtk.ScrolledWindow(propagate_natural_height=True, max_content_height=520,
                                              hscrollbar_policy=Gtk.PolicyType.NEVER)
        for m in ("start", "end"):
            getattr(self.rv_chart_sc, f"set_margin_{m}")(10)
        self.rv_chart_rev = Gtk.Revealer(child=self.rv_chart_sc, transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        return self.rv_chart_rev

    def _rv_charts_src(self):
        """Charts source = what the review player plays; „Wszystkie razem” = mixes, labelled as such."""
        pa, pb = self.ab.paths or (None, None)
        mix = getattr(self, "_rv_mix", False)
        return dict(before=pa, after=pb, mix=mix, before_label=tr("ch_mix_before" if mix else "dr_before"),
                    after_label=tr("ch_mix_after" if mix else "dr_after"))

    def _rv_charts_update(self, mix):
        self._rv_mix = mix
        if self.rv_panel is not None:
            self.rv_panel.set_sources(self._rv_charts_src())

    def _rv_chart_toggled(self, b):
        """Charts follow the review player: the heard side is highlighted, the line = real playback position."""
        on = b.get_active()
        if on and self.rv_panel is None:
            from .charts import ChartsPanel
            self.rv_panel = ChartsPanel(self._rv_charts_src(), embedded=True)
            self.rv_panel.bind_player(self.ab)
            self.rv_chart_sc.set_child(self.rv_panel)
        self.rv_chart_rev.set_reveal_child(on)
        if self.rv_panel is not None:
            self.rv_panel.reveal(on)

    def _rv_enable(self, on):
        self.rv_chart.set_sensitive(on)
        for w in (self.rv_play, self.rv_a, self.rv_b, self.rv_pos):
            w.set_sensitive(on)
        n = sum(1 for it in self.items if it.get("res", {}).get("status") == "ok")
        self.rv_all.set_sensitive(n >= 2 and not self.running)

    def review_all(self):
        """Wszystkie zaznaczone wyniki razem (jak w projekcie: przesunięcia, głośności, z podkładem):
        Przed = oryginały, Po = wyniki. Obie sumy liczone w tle, potem ten sam odsłuch A/B."""
        sel = [it for it in self.items if it.get("res", {}).get("status") == "ok"
               and (not it.get("check") or it["check"].get_active())]
        if len(sel) < 2:
            sel = [it for it in self.items if it.get("res", {}).get("status") == "ok"]
        before, after = [], []
        for it in sel:
            r = it["res"]
            t = next((t for t in self.page.tracks if t.path == it["path"]), None) if it["preset"] else None
            if t is not None and t.mute:
                continue
            off, g = (t.offset_ms / 1000, t.volume_db) if t is not None else (0.0, 0.0)
            before.append((r["path"], off, g))
            after.append((r["out"], off, g))
        b = self.page.backing
        if b is not None and b.dry and not b.mute and os.path.exists(b.dry):
            before.append((b.dry, 0.0, b.volume_db))
            after.append((b.dry, 0.0, b.volume_db))
        if len(before) < 2:
            return
        fs = self.page.fs or 48000
        self.ab.stop()
        self._rv_enable(False)
        self.rv_all.set_sensitive(False)
        self.rv_name.set_label(tr("sb_all_wait"))
        self._all_tok = tok = getattr(self, "_all_tok", 0) + 1
        futs = [self.ex.submit(B.mix_set, before, fs), self.ex.submit(B.mix_set, after, fs)]
        n = len(sel)

        def done(_f):
            if tok != self._all_tok or not all(f.done() for f in futs):
                return False
            try:
                (pa, la), (pb, lb) = futs[0].result(), futs[1].result()
                ga, gb = ABPlayer.matched_gains(la, lb)[:2] if la > -69 and lb > -69 else (0.0, 0.0)
                self.page.mixer.stop()
                self.ab.load(pa, pb, ga, gb)
                self.ab.set_side("b" if self.rv_b.get_active() else "a")
                self._rv_charts_update(True)
            except Exception as e:  # noqa: BLE001
                L.log(f"batch all-together: {e}", "error", tag="batch")
                self.rv_name.set_label(tr("sb_all_err"))
                self._rv_enable(True)
                return False
            self.rv_item = None
            for o in self.items:
                o["row"].remove_css_class("accent")
            self.rv_name.set_label(tr("sb_all_name", n=n))
            self._rv_enable(True)
            self.ab.play()
            return False
        for f in futs:
            f.add_done_callback(lambda f: GLib.idle_add(done, f))

    def review(self, it, play=False):
        """Wybrany wynik: oryginał (Przed) i gotowy plik (Po) grają razem, przełącznik zmienia słyszalny."""
        r = it.get("res")
        if not r or r.get("status") != "ok":
            return
        self.rv_item = it
        for o in self.items:
            o["row"].remove_css_class("accent") if o is not it else o["row"].add_css_class("accent")
        la, lb = r.get("lufs_in"), r.get("lufs")
        ga, gb = ABPlayer.matched_gains(la, lb)[:2] if la is not None and lb is not None and la > -69 else (0.0, 0.0)
        try:
            self.page.mixer.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.ab.load(r["path"], r["out"], ga, gb)
            self.ab.set_side("b" if self.rv_b.get_active() else "a")
            self._rv_charts_update(False)
        except Exception as e:  # noqa: BLE001
            L.log(f"batch A/B: {e}", "error", tag="batch")
            return
        self.rv_name.set_label(r["name"])
        self._rv_enable(True)
        if play:
            self.ab.play()

    def _ab_sync(self):
        self.rv_play.set_icon_name("media-playback-pause-symbolic" if self.ab.playing
                                   else "media-playback-start-symbolic")

    def _rv_seek(self, _scale, _scroll, value):
        if self.ab.pipe:
            self.ab.seek(max(0.0, value), now=True)
        return False

    def _rv_tick(self):
        if not self.get_visible() and not self.running:
            return self.ab.pipe is not None or self.get_realized()
        if self.ab.pipe:
            d, pos = self.ab.duration(), self.ab.position()
            adj = self.rv_pos.get_adjustment()
            if d > 0 and abs(adj.get_upper() - d) > 0.01:
                adj.set_upper(d)
            adj.set_value(min(pos, adj.get_upper()))
            self.rv_time.set_label(f"{int(pos // 60)}:{int(pos % 60):02d} / {int(d // 60)}:{int(d % 60):02d}")
        return True

    # ------------------------------------------------------------------ wdrożenie do projektu
    def accept(self):
        """Akceptuj: zaznaczone gotowe wyniki trafiają do projektu (wokal z projektu – podmieniony w miejscu,
        plik z dysku – nowa ścieżka). Preset Sample: obróbka już jest w pliku, nic nie liczy się drugi raz."""
        from ..engine import report as RP
        from .smart_report import SmartReport, remove_items
        ok = [it for it in self.items if it.get("res", {}).get("status") == "ok"]
        take = [it for it in ok if it.get("check") and it["check"].get_active()]
        if not take:
            return
        self.ab.stop()
        skip = [it for it in ok if it not in take]
        picks = [(it["path"], it["res"]["out"], bool(it["preset"])) for it in take]
        # sprzątanie: nieodebrane wyniki -> kosz; sumy „Wszystkie razem” z cache
        gone = [RP.cleanup_item(it["res"]["out"], "trash") for it in skip]
        mixdir = os.path.abspath(os.path.join(os.path.expanduser("~/.cache"), "linux-project-mastering-audio", "batch_mix"))
        if os.path.isdir(mixdir) and os.listdir(mixdir):
            gone.append(RP.cleanup_item(mixdir, "cache", tr("rp_cl_mix")))
        acts = [dict(text=tr("rp_b_take", name=os.path.basename(it["res"]["out"])), kind="plan") for it in take]
        acts += [dict(text=tr("rp_b_skip", name=os.path.basename(it["res"]["out"])), kind="kept") for it in skip]
        rp = RP.finish(dict(title="SMART BATCH REPORT", context=tr("rp_ctx_batch_accept"), subject="", status="analysis",
                            diagnostics=[], actions=acts, result=[], cleanup=dict(on_accept=gone),
                            recommendation=dict(level="ok", text=tr("rp_rec_batch", n=len(take)))), tr, scored=False)

        def go(_i):
            n = self.page.batch_accept(picks)
            k, size, sk = remove_items(gone, self.page.win.protected_paths() | {it["res"]["out"] for it in take})
            self.page.win.toast(tr("sb_accepted", n=n) + (" · " + tr("rp_cl_done", n=k, size=RP.mb(size)) if k else "") +
                                (" · " + tr("rp_cl_kept", n=sk) if sk else ""))
            self.close()
            return False
        SmartReport(self, [rp], on_accept=go, on_reject=lambda _i: None, accept_label=tr("rp_accept"),
                    reject_label=tr("rp_cancel")).present()

    # ------------------------------------------------------------------ materiały
    def pick_files(self):
        dlg = Gtk.FileDialog(title=tr("sb_pick"))
        flt = Gtk.FileFilter(name=tr("sb_audio"))
        for p in AUDIO:
            flt.add_pattern(p)
            flt.add_pattern(p.upper())
        fl = Gio.ListStore.new(Gtk.FileFilter)
        fl.append(flt)
        dlg.set_filters(fl)

        def done(d, res):
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return
            self.add_paths([files.get_item(i).get_path() for i in range(files.get_n_items())])
        dlg.open_multiple(self, None, done)

    def add_tracks(self):
        """Wokale z projektu: każdy zachowuje swój preset (wybrany świadomie w zakładce)."""
        for t in self.page.tracks:
            manual = dict(t.manual or self.page.manual) if t.preset == "manual" else None
            self._add(t.path, t.preset, manual)
        self._changed()

    def add_paths(self, paths):
        for p in paths:
            if p and os.path.isfile(p):
                self._add(p, None, None)
        self._changed()

    def _add(self, path, preset, manual):
        if self.running or any(it["path"] == path for it in self.items):
            return
        row = Adw.ActionRow(title=GLib.markup_escape_text(os.path.basename(path)),
                            subtitle=tr("vp_" + preset) if preset else tr("sb_auto"))
        icon = Gtk.Image(icon_name=ICON["wait"])
        row.add_prefix(icon)
        self.list.append(row)
        self.items.append(dict(path=path, preset=preset, manual=manual, status="wait", row=row, icon=icon))

    def clear(self):
        if self.running:
            return
        for it in self.items:
            self.list.remove(it["row"])
        self.items = []
        self._changed()

    def _changed(self):
        n = len(self.items)
        self.start_btn.set_sensitive(n > 0 and not self.running)
        self.clear_btn.set_sensitive(n > 0 and not self.running)
        if n and not self.out_dir:
            self.out_row.set_subtitle(GLib.markup_escape_text(self._default_out()))

    def _default_out(self):
        base = os.path.dirname(self.items[0]["path"]) if self.items else os.path.expanduser("~")
        return os.path.join(base, "PMA Batch " + time.strftime("%Y-%m-%d %H.%M"))

    def pick_out(self):
        dlg = Gtk.FileDialog(title=tr("sb_out"))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            self.out_dir = f.get_path()
            self.out_row.set_subtitle(GLib.markup_escape_text(self.out_dir))
        dlg.select_folder(self, None, done)

    # ------------------------------------------------------------------ kolejka
    def start(self):
        if self.running or not self.items:
            return
        out = self.out_dir or self._default_out()
        try:
            os.makedirs(out, exist_ok=True)
            if not os.access(out, os.W_OK):
                raise PermissionError(out)
        except OSError as e:
            self.page.win.toast(tr("sb_out_err", err=str(e)))
            return
        self.out_used = out
        self.running, self.cancelled = True, False
        self.results = []
        self.ab.stop()
        self._rv_enable(False)
        self.rv_name.set_label(tr("sb_review_wait"))
        for it in self.items:
            it["status"] = "wait"
            it["icon"].set_from_icon_name(ICON["wait"])
            for k in ("check", "play", "rep"):
                if it.get(k):
                    it["row"].remove(it[k])
                    it[k] = None
            it["res"] = {}
        self.queue = list(self.items)
        self.active = 0
        self.mem_used = 0
        self.limit = J.workers()
        for w in self.src_widgets + (self.start_btn, self.clear_btn, self.accept_btn):
            w.set_sensitive(False)
        self.stop_btn.set_visible(True)
        self.progress.set_visible(True)
        self.report.set_visible(False)
        self.open_btn.set_visible(False)
        self.t0 = time.time()
        L.log(f"smart batch: {len(self.items)} files, {self.limit} workers -> {out}", tag="batch")
        self._fill()
        self._progress()

    def _fill(self):
        ctx = self.page.album_preset
        while self.queue and self.active < self.limit and not self.cancelled:
            it = self.queue[0]
            est = it.setdefault("mb", est_mb(it["path"]))
            # pamięć: długie pliki nie startują razem (render ~4 MB na sekundę nagrania) – zawsze co najmniej jeden
            avail = J._avail_mb()
            if self.active and self.mem_used + est > avail * 0.7:
                break
            self.queue.pop(0)
            if not self.active and est > avail * 0.9:      # nie zmieści się nawet sam – pomiń zamiast ryzykować
                self.active += 1
                self.mem_used += est
                self._done(it, dict(path=it["path"], name=os.path.basename(it["path"]), status="skipped",
                                    error="no_memory", need=est / 1024, free=avail / 1024, repair=[], kind=None,
                                    preset=it["preset"]))
                continue
            self.mem_used += est
            it["status"] = "run"
            it["icon"].set_from_icon_name(ICON["run"])
            it["row"].set_subtitle(tr("sb_working"))
            self.active += 1
            manual = it["manual"] if it["preset"] else (dict(self.page.manual) if ctx == "manual" else None)
            try:
                fut = self.ex.submit(B.process_file, it["path"], self.out_used, ctx, manual,
                                     self.clean_sw.get_active(), it["preset"])
            except Exception as e:  # noqa: BLE001 – pula zamknięta / zepsuta
                self._done(it, dict(path=it["path"], name=os.path.basename(it["path"]), status="error",
                                    error=str(e), repair=[], kind=None, preset=it["preset"]))
                continue
            fut.add_done_callback(lambda f, it=it: GLib.idle_add(self._finished, it, f))

    def _finished(self, it, fut):
        try:
            r = fut.result()
        except Exception as e:  # noqa: BLE001 – np. proces roboczy padł (brak pamięci)
            r = dict(path=it["path"], name=os.path.basename(it["path"]), status="error",
                     error=tr("sb_worker_died") if "Broken" in type(e).__name__ else (str(e) or "worker"),
                     repair=[], kind=None, preset=it["preset"])
        self._done(it, r)
        return False

    def _done(self, it, r):
        self.active -= 1
        self.mem_used -= it.get("mb", 0)
        self.results.append(r)
        it["status"] = r["status"]
        it["icon"].set_from_icon_name(ICON.get(r["status"], ICON["error"]))
        it["res"] = r
        if r["status"] == "ok":
            chk = Gtk.CheckButton(active=True, valign=Gtk.Align.CENTER, tooltip_text=tr("sb_take"))
            chk.connect("toggled", lambda *_: self._accept_state())
            it["check"] = chk
            pb = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text=tr("sb_review"))
            pb.add_css_class("flat")
            pb.connect("clicked", lambda *_b, it=it: self.review(it, play=True))
            it["play"] = pb
            it["row"].add_suffix(pb)
            rb = Gtk.Button(icon_name="x-office-document-symbolic", valign=Gtk.Align.CENTER, tooltip_text=tr("rp_menu"))
            rb.add_css_class("flat")
            rb.connect("clicked", lambda *_b, it=it: self.smart_report(it))
            it["rep"] = rb
            it["row"].add_suffix(rb)
            it["row"].add_suffix(chk)
            it["row"].set_activatable(True)
            it["row"].connect("activated", lambda *_r, it=it: self.review(it))
            kind = tr("sb_kind_" + r["kind"]) if r.get("kind") else tr("sb_kind_track")
            it["row"].set_subtitle(GLib.markup_escape_text(f"{kind} → {tr('vp_' + r['preset'])} · "
                                                           f"{os.path.basename(r['out'])}"))
        else:
            why = (tr("sb_why_no_memory", need=r.get("need", 0), free=r.get("free", 0)) if r["error"] == "no_memory"
                   else tr("sb_why_" + r["error"]) if r["error"] in ("too_short", "silent", "unreadable") else r["error"])
            it["row"].set_subtitle(GLib.markup_escape_text(f"{tr('sb_skipped')} – {why}"))
        self._progress()
        self._fill()
        if self.active == 0 and (not self.queue or self.cancelled):
            self._all_done()

    def _progress(self):
        n = len(self.items)
        d = len(self.results)
        self.progress.set_fraction(d / n if n else 0)
        self.progress.set_text(tr("sb_progress", d=d, n=n))

    def stop(self):
        if not self.running:
            return
        self.cancelled = True
        self.stop_btn.set_sensitive(False)
        for it in self.queue:
            it["status"] = "cancelled"
            it["icon"].set_from_icon_name(ICON["cancelled"])
            it["row"].set_subtitle(tr("sb_cancelled"))
        self.queue = []
        if self.active == 0:
            self._all_done()

    def _all_done(self):
        self.running = False
        self.stop_btn.set_visible(False)
        self.stop_btn.set_sensitive(True)
        for w in self.src_widgets:
            w.set_sensitive(True)
        self._changed()
        order = {it["path"]: k for k, it in enumerate(self.items)}
        self.results.sort(key=lambda r: order.get(r["path"], 0))
        text = B.report_text(self.results, tr)
        if self.cancelled:
            text += "\n\n" + tr("sb_was_cancelled")
        text += "\n\n" + tr("sb_time", s=time.time() - self.t0)
        self.report_path = None
        if any(r["status"] == "ok" for r in self.results):
            try:
                self.report_path = B.unique_path(self.out_used, "PMA Batch report", ".txt")
                with open(self.report_path, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            except OSError as e:
                L.log(f"smart batch: report not saved ({e})", "error", tag="batch")
        self.report.get_buffer().set_text(text)
        self.report.set_visible(True)
        self.open_btn.set_visible(any(r["status"] == "ok" for r in self.results))
        self.rep_btn.set_visible(bool(self.results))
        ok = sum(r["status"] == "ok" for r in self.results)
        self.page.win.last_batch = dict(n=len(self.items), ok=ok, err=len(self.results) - ok)
        L.log(f"smart batch: done {ok}/{len(self.items)}", "ok", tag="batch")
        self.page.win.toast(tr("sb_done", ok=ok, n=len(self.items)))
        self.progress.set_text(tr("sb_review"))
        self._accept_state()
        first = next((it for it in self.items if it.get("res", {}).get("status") == "ok"), None)
        if first:
            self.review(first)

    def _accept_state(self):
        self.accept_btn.set_sensitive(not self.running and any(
            it.get("check") and it["check"].get_active() for it in self.items))

    def smart_report(self, it=None):
        """SMART REPORT każdego pliku; Weź / Nie bierz = ptaszek „do projektu”."""
        from ..engine import report as RP
        from .smart_report import SmartReport
        done = [i for i in self.items if i.get("res")]
        if not done:
            return
        reps = [RP.batch_file(i["res"], tr) for i in done]
        for i, rp in zip(done, reps):                      # 0.28: spectrum of the source vs the processed file
            if i["res"].get("out") and os.path.exists(i["res"]["out"]):
                rp["charts"] = dict(before=i["res"]["path"], after=i["res"]["out"])
        start = done.index(it) if it in done else 0

        def take(n, on):
            c = done[n].get("check")
            if c:
                c.set_active(on)
            return True                                   # okno raportu zostaje – można przejść do następnego
        SmartReport(self, reps, on_accept=lambda n: take(n, True), on_reject=lambda n: take(n, False),
                    accept_label=tr("rp_take"), reject_label=tr("rp_skip"), start=start).present()

    def open_out(self):
        Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(self.out_used).get_uri(), None)

    def _on_close(self, *_):
        if self.rv_panel is not None:
            self.rv_panel.unbind()
        self.ab.stop()
        if self.running:                  # zamknięcie okna zatrzymuje kolejkę (bieżące pliki dokończą się w tle)
            self.stop()
        return False
