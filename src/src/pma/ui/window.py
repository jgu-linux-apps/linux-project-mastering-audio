"""Okno główne: dwie zakładki – WOKAL (mastering i scalanie ścieżek) i ALBUM (normalizacja)."""
import json
import os

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .. import APP_NAME, VERSION, i18n  # noqa: E402
from .. import log as L  # noqa: E402
from .terminal import MiniTerminal  # noqa: E402
from ..i18n import tr  # noqa: E402
from .album_page import AlbumPage  # noqa: E402
from .vocal_page import VocalPage  # noqa: E402


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, executor):
        super().__init__(application=app, title=APP_NAME)
        self.app = app
        self.project_path = None
        self.set_default_size(1280, 900)
        self.set_size_request(780, 620)

        self.vocal = VocalPage(self, executor)
        self.album = AlbumPage(self, executor)
        self.views = Adw.ViewStack()
        self.views.add_titled_with_icon(self.vocal, "vocal", tr("tab_vocal"), "audio-input-microphone-symbolic")
        self.views.add_titled_with_icon(self.album, "album", tr("tab_album"), "media-optical-symbolic")

        hb = Adw.HeaderBar()
        hb.set_title_widget(Gtk.Box())                    # tytuł okna zbędny – miejsce na pasek menu
        self._build_actions()
        self.menubar = Gtk.PopoverMenuBar.new_from_model(self._menubar_model())
        for cid, b in self._menu_items:
            self.menubar.add_child(b, cid)
        self.menubar.add_css_class("pma-menubar")
        hb.pack_start(self.menubar)
        hb.pack_start(Adw.ViewSwitcher(stack=self.views, policy=Adw.ViewSwitcherPolicy.WIDE))
        menu = Gio.Menu()
        lang = Gio.Menu()
        lang.append("Polski", "app.language::pl")
        lang.append("English", "app.language::en")
        menu.append_submenu(tr("language"), lang)
        theme = Gio.Menu()
        for k in ("system", "aurora", "neon", "holo", "analog", "pro"):
            theme.append(tr("theme_" + k), f"app.theme::{k}")
        menu.append_submenu(tr("theme"), theme)
        menu.append(tr("about"), "app.about")
        hb.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True))
        self.term_btn = Gtk.ToggleButton(icon_name="utilities-terminal-symbolic", tooltip_text=tr("terminal"))
        hb.pack_end(self.term_btn)
        from .assistant import AssistantButton
        self.asst_done = {}              # Smart Project Assistant: wykonane operacje {rodzaj: {plik: {fp, …}}}
        self.last_batch = None
        self.assistant = AssistantButton(self)
        hb.pack_end(self.assistant)

        tv = Adw.ToolbarView()
        tv.add_top_bar(hb)
        overlay = Gtk.Overlay(child=self.views)
        self.term = MiniTerminal(on_close=lambda: self.term_btn.set_active(False))
        self.term.set_halign(Gtk.Align.END)
        self.term.set_valign(Gtk.Align.START)
        for m in ("top", "end"):
            getattr(self.term, f"set_margin_{m}")(12)
        overlay.add_overlay(self.term)
        self.term_btn.connect("toggled", self._on_term)
        self.term.set_visible(False)          # schowany przy starcie – otwiera się dopiero po kliknięciu
        self.toasts = Adw.ToastOverlay(child=overlay)
        tv.set_content(self.toasts)
        self.set_content(tv)
        # wąskie okno: zakładka Album w jednej kolumnie
        # węższe okno: przyciski paska osi czasu bez podpisów (same ikony z podpowiedziami)
        bp_mid = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 1500sp"))
        for lb in self.vocal.tl_labels:
            bp_mid.add_setter(lb, "visible", False)
        self.add_breakpoint(bp_mid)
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 960sp"))
        for lb in self.vocal.tl_labels:                       # tu też – działa ostatni pasujący breakpoint
            bp.add_setter(lb, "visible", False)
        bp.add_setter(self.album.columns, "orientation", Gtk.Orientation.VERTICAL)
        bp.add_setter(self.album.columns, "homogeneous", False)
        self.add_breakpoint(bp)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.add_controller(keys)
        if os.environ.get("PMA_START_TAB") == "album":
            self.views.set_visible_child_name("album")

    def _on_key(self, _c, keyval, _code, state):
        """Spacja = start / stop odtwarzania w bieżącej zakładce (poza polami do wpisywania tekstu)."""
        if keyval == Gdk.KEY_End and not state & Gdk.ModifierType.CONTROL_MASK and \
                self.views.get_visible_child_name() == "vocal" and not isinstance(self.get_focus(), (Gtk.Editable, Gtk.Text)):
            self.vocal.to_end()
            return True
        if keyval == Gdk.KEY_Home and not state & Gdk.ModifierType.CONTROL_MASK:
            w = self.get_focus()
            while w is not None:
                if isinstance(w, (Gtk.Editable, Gtk.Text, Gtk.TextView)):
                    return False
                w = w.get_parent()
            if self.views.get_visible_child_name() == "vocal":
                self.vocal.to_start()
            elif self.album.ab.pipe:
                self.album.ab.seek(0, now=True)
            return True
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        redo = bool(ctrl and (keyval in (Gdk.KEY_y, Gdk.KEY_Y)
                              or (keyval in (Gdk.KEY_z, Gdk.KEY_Z) and state & Gdk.ModifierType.SHIFT_MASK)))
        ctrl_z = bool(ctrl and keyval in (Gdk.KEY_z, Gdk.KEY_Z)) or redo
        if not ctrl_z and (keyval != Gdk.KEY_space or state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK)):
            return False
        focus = self.get_focus()
        w = focus
        while w is not None:
            if isinstance(w, (Gtk.Editable, Gtk.Text, Gtk.TextView)):
                return False
            w = w.get_parent()
        if ctrl_z:                                    # Ctrl+Z w całej zakładce Wokal, nie tylko na osi czasu
            if self.views.get_visible_child_name() == "vocal":
                self.vocal.tl_action("redo" if redo else "undo")
                return True
            if self.views.get_visible_child_name() == "album":       # 0.29: SMART AUTO w ALBUM
                self.album.history("redo" if redo else "undo")
                return True
            return False
        if self.views.get_visible_child_name() == "album":
            if self.album.ab.pipe:
                self.album.ab.toggle()
                return True
            return False
        if self.vocal.mixer.pipe:
            self.vocal.play_toggle()
            return True
        return False

    def _on_term(self, btn):
        on = btn.get_active()
        self.term.set_visible(on)

    @property
    def busy(self):
        return self.vocal.busy or self.album.busy

    def doctor(self):
        """Efekty → Mastering Doctor: kontekst bieżącej zakładki (Album – gotowe utwory, Wokal – nagrania)."""
        if self.views.get_visible_child_name() == "album":
            self.album.doctor()
        else:
            self.vocal.doctor()

    # ------------------------------------------------------------------ Smart Project Assistant
    def assistant_note(self, kind, path=None, **extra):
        """Zapamiętaj wykonaną operację (z odciskiem pliku) – asystent nie zaproponuje jej ponownie,
        dopóki materiał się nie zmieni."""
        from ..engine.assistant import fingerprint
        if path is None:
            self.asst_done[kind] = dict(extra)
        else:
            self.asst_done.setdefault(kind, {})[path] = dict(fp=fingerprint(path), **extra)

    def protected_paths(self):
        """Pliki, których sprzątanie nigdy nie rusza: oryginały i wszystko, czego projekt używa teraz."""
        v, a = self.vocal, self.album
        out = set()
        for t in v._all():
            out |= {t.path, t.repaired, getattr(t, "parent", t).repaired}
            out |= set(t.raw or ()) | {t.dry, t.wet}
        if v.backing:
            out |= {v.backing.path, v.backing.dry}
        for t in a.tracks:
            out |= {t.path, getattr(t, "fixed", None), t.info.path if t.info else None}
        return {p for p in out if p}

    def album_export_key(self):
        from ..engine.assistant import fingerprint
        a = self.album
        return repr((a._key(), [(t.info.path, fingerprint(t.info.path)) for t in a.tracks if t.info]))

    def assistant_snapshot(self):
        v, a = self.vocal, self.album
        vocals = [dict(name=os.path.basename(t.path), path=t.path, rendering=t.raw is None and not t.error,
                       error=t.error, smart=t.preset not in ("manual", "sample", "raw"), preset=t.preset,
                       smart_off=bool(getattr(t, "smart_off", False)),
                       cleaned=any(op[0] == "clean" for op in t.ops)) for t in v.tracks]
        album = [dict(name=os.path.basename(t.path), path=t.path, analyzing=t.info is None,
                      error=bool(t.info and t.info.error), fixed=bool(getattr(t, "fixed", None)))
                 for t in a.tracks]
        roles = self._asst_roles_now()
        return dict(vocals=vocals, album=album, album_busy=a.busy, master=a._master() if a.tracks else None,
                    export_key=self.album_export_key() if a.tracks else None, batch=self.last_batch,
                    done=self.asst_done, vocal_mode=v.auto_mode, album_mode=a.auto_mode,
                    roles=roles if isinstance(roles, dict) and not roles.get("error") else None,
                    roles_error=isinstance(roles, dict) and bool(roles.get("error")),
                    vocal_auto_done=bool(getattr(v, "_auto_last", None) and v._auto_last.get("changed")),
                    album_auto_done=bool(getattr(a, "_auto_undo", None)),
                    album_stats=self._asst_album_stats() if a.tracks else None)

    # ------------------------------------------------------------ Smart Assistant ★ context (0.29 stage 8)
    def _asst_roles_key(self):
        v = self.vocal
        from ..engine.assistant import fingerprint
        return tuple((t.path, fingerprint(t.path), round(t.volume_db, 1), bool(getattr(t, "vol_lock", False)),
                      (t.role or {}).get("role"), (t.role or {}).get("state")) for t in v.tracks)

    def _asst_roles_now(self):
        """Roles of the vocal tracks from the existing balance analysis (read-only, no change). Cached per track set."""
        c = getattr(self, "_asst_roles", None)
        return c[1] if c and c[0] == self._asst_roles_key() else None

    def assistant_prepare(self):
        """Popover opened: measure the vocal roles in the background if the track set changed (never in the tick)."""
        v = self.vocal
        key = self._asst_roles_key()
        if len(v.tracks) < 2 or getattr(self, "_asst_roles_job", None) == key or self._asst_roles_now() is not None:
            return
        if any(t.raw is None or t.error for t in v.tracks):
            return
        try:
            specs = [sp for _t, sp in v._balance_specs()]
        except Exception:  # noqa: BLE001
            return
        from ..engine.intel.auto import balance as BAL
        self._asst_roles_job = key
        fut = v.ex.submit(BAL.plan, specs, v.manual_roles())

        def done(f):
            try:
                res = f.result()
            except Exception as e:  # noqa: BLE001
                res = dict(error=str(e)[:200])
            if self._asst_roles_job == key:
                self._asst_roles = (key, res)
                GLib.idle_add(lambda: v.set_role_hints(res) and False)
                self._asst_roles_job = None
                GLib.idle_add(lambda: self.assistant.refresh(self.assistant.pop.get_visible()) and False)
        fut.add_done_callback(done)

    def _asst_album_stats(self):
        a = self.album
        infos = [t.info for t in a.tracks if t.info and not t.info.error]
        st = dict(lufs=[i.lufs for i in infos if i.lufs > -69], lra=[i.lra for i in infos if i.lufs > -69])
        sa = [a._sa[i.path] for i in infos if i.path in a._sa]
        if len(sa) >= 2 and len(sa) == len(infos):
            from ..engine import album_smart as AS
            try:
                st["tone_spread"] = float(AS.spread(sa))
            except Exception:  # noqa: BLE001
                pass
        st["ref"] = bool(a.ref_path)
        st["ref_name"] = os.path.basename(a.ref_path) if a.ref_path else ""
        st["ref_matched"] = any((t.recipe or {}).get("refmatch") for t in a.tracks if getattr(t, "recipe", None))
        st["meta"] = bool(a.artist_row.get_text().strip() and a.album_row.get_text().strip())
        pre = getattr(a, "_pre_found", None)
        st["pre_warn"] = sum(1 for f in pre if f["sev"] == "warn") if pre else 0
        return st

    def assistant_run(self, action):
        """Rekomendowana operacja = istniejąca funkcja. Nic nie dzieje się bez kliknięcia użytkownika."""
        from ..engine.assistant import status
        v, a = self.vocal, self.album
        if action in ("clean_new", "clean_changed", "clean_report"):
            self.views.set_visible_child_name("vocal")
            if action == "clean_new":                       # najpierw analiza i plan, zmiany dopiero po „Zastosuj”
                tr_ = [t for t in v.tracks if status(self.asst_done, "clean", t.path) == "never"
                       and not any(op[0] == "clean" for op in t.ops)]
                if tr_:
                    v.smart_analyze_all(tr_)
                else:
                    self.toast(tr("sc_nothing"))
            elif action == "clean_changed":
                v.smart_clean("both", [t for t in v.tracks if status(self.asst_done, "clean", t.path) == "changed"])
            else:
                v.smart_clean("repair", [t for t in v.tracks
                                         if (self.asst_done.get("clean") or {}).get(t.path, {}).get("warn")])
        elif action == "doctor_vocal":
            self.views.set_visible_child_name("vocal")
            v.doctor()
        elif action == "doctor_album":
            self.views.set_visible_child_name("album")
            a.doctor()
        elif action == "album_smart":
            from ..engine import master as M
            self.views.set_visible_child_name("album")
            a.master_row.set_selected(M.ORDER.index("smart"))
            self.toast(tr("as_smart_on"))
        elif action == "vocal_auto":                        # runs in the mode the USER chose (AUTO or ASSISTED)
            self.views.set_visible_child_name("vocal")
            if v.auto_mode != "manual":
                v.smart_auto()
        elif action == "album_auto":
            self.views.set_visible_child_name("album")
            if a.auto_mode != "manual":
                a.smart_auto()
        elif action == "album_ref":
            self.views.set_visible_child_name("album")
            a.ref_compare()
        elif action == "export":
            self.views.set_visible_child_name("album")
            a.start()
        elif action == "export_report":
            self.views.set_visible_child_name("album")
            txt = getattr(a, "_last_text", None)
            if txt:
                a.show_report(txt)
        elif action == "open_export":
            from . import common as C
            d = (self.asst_done.get("export") or {}).get("out")
            if d and os.path.isdir(d):
                C.open_folder(self, d)
        GLib.timeout_add(300, lambda: self.assistant.refresh() and False)

    def _smart_clean(self, mode):
        """Efekty → Smart Cleanup / Repair – wokale (przełącza na zakładkę Wokal)."""
        self.views.set_visible_child_name("vocal")
        self.vocal.smart_clean(mode)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=text, timeout=4))

    def add_files(self, paths):
        proj = [p for p in paths if p.endswith(self.PROJECT_EXT)]
        if proj:
            self.open_project(proj[0])
            paths = [p for p in paths if not p.endswith(self.PROJECT_EXT)]
            if not paths:
                return
        page = self.views.get_visible_child()
        page.add_files(paths)

    # ------------------------------------------------------------------ projekt
    PROJECT_EXT = ".pmaproj"

    def save_project(self, path=None):
        if path is None:
            dlg = Gtk.FileDialog(title=tr("project_save"), initial_name=os.path.basename(
                self.project_path or tr("project_default") + self.PROJECT_EXT))
            if self.project_path:
                dlg.set_initial_folder(Gio.File.new_for_path(os.path.dirname(self.project_path)))
            dlg.set_filters(self._project_filters())

            def done(d, res):
                try:
                    p = d.save_finish(res).get_path()
                except GLib.Error:
                    return
                if not p.endswith(self.PROJECT_EXT):
                    p += self.PROJECT_EXT
                self.save_project(p)
            dlg.save(self, None, done)
            return
        data = dict(app="linux-project-mastering-audio", format=1, version=VERSION,
                    tab=self.views.get_visible_child_name(),
                    vocal=self.vocal.get_state(), album=self.album.get_state(), assistant=self.asst_done)
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(path + ".tmp", path)
        except OSError as e:
            self.toast(f"{tr('error')}: {e}")
            return
        self.project_path = path
        self._add_recent(path)
        self.set_title(f"{os.path.basename(path)} – {APP_NAME}")
        L.log(f"projekt zapisany: {path}", "ok", tag="project")
        self.toast(tr("project_saved", name=os.path.basename(path)))
        self.mark_saved()
        then, self._after_save = getattr(self, "_after_save", None), None
        if then:
            then()

    # ------------------------------------------------------------------ pasek menu (Plik / Edycja / Efekty)
    def _build_actions(self):
        v = self.vocal
        for name, cb in (("save-as", lambda: self.save_project(None)),
                         ("undo", lambda: self.album.history("undo") if self.views.get_visible_child_name() == "album"
                          else v.tl_action("undo")),
                         ("redo", lambda: self.album.history("redo") if self.views.get_visible_child_name() == "album"
                          else v.tl_action("redo")), ("cut", lambda: v.tl_action("cut")),
                         ("copy", lambda: v.tl_action("copy")), ("paste", lambda: v.tl_action("paste")),
                         ("silence", lambda: v.tl_action("silence")),
                         ("fx-intro", v.scratch_intro_dialog), ("fx-dj", v.dj_booth),
                         ("fx-patterns", v.scratch_dialog), ("fx-manual", v.manual_dialog), ("recent-clear", self._clear_recent),
                         ("doctor", self.doctor), ("sc-both", lambda: self._smart_clean("both")),
                         ("sc-clean", lambda: self._smart_clean("clean")),
                         ("sc-repair", lambda: self._smart_clean("repair")),
                         ("batch", lambda: v.batch_dialog()),
                         ("sreport", lambda: (self.views.set_visible_child_name("vocal"), v.smart_report())),
                         ("sanalyze", lambda: (self.views.set_visible_child_name("vocal"), v.smart_analyze_all()))):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, cb=cb: cb())
            self.add_action(a)
        tool = Gio.SimpleAction.new_stateful("tool", GLib.VariantType.new("s"), GLib.Variant("s", "move"))

        def on_tool(act, val):
            act.set_state(val)
            v.set_tool(val.get_string())
        tool.connect("activate", on_tool)
        self.add_action(tool)
        va = Gio.SimpleAction.new("vfx", GLib.VariantType.new("s"))          # 1.2.0 Efekty → Efekty wokalne ▸
        va.connect("activate", lambda _a, k: (self.views.set_visible_child_name("vocal"), v.fx_dialog(k.get_string())))
        self.add_action(va)
        pa = Gio.SimpleAction.new("preset", GLib.VariantType.new("s"))
        pa.connect("activate", lambda _a, k: v.cards[k.get_string()].set_active(True))
        self.add_action(pa)
        la = Gio.SimpleAction.new("level-all", None)
        la.connect("activate", lambda *_: v.level_all())
        self.add_action(la)
        a = Gio.SimpleAction.new("recent", GLib.VariantType.new("s"))
        a.connect("activate", lambda _a, p: self.open_project(p.get_string()))
        self.add_action(a)

    def _menubar_model(self):
        bar = Gio.Menu()

        self._menu_items = []
        self._subpops = []                              # GTK4 nie rysuje ikon przy podpisach – własne wiersze

        def row(label, action, icon, sub=None):
            """Wiersz menu: ikona + nazwa (+ szary opis pod spodem)."""
            name, _, target = action.partition("::")
            b = Gtk.Button(action_name=name)
            if target:
                b.set_action_target_value(GLib.Variant("s", target))
            b.add_css_class("flat")
            b.add_css_class("pma-menuitem")
            box = Gtk.Box(spacing=10)
            box.append(Gtk.Image(icon_name=icon, pixel_size=20 if sub else 16))
            if sub:                                        # dwie linie: nazwa + co się stanie
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
                col.append(Gtk.Label(label=label, xalign=0))
                d = Gtk.Label(label=sub, xalign=0)
                d.add_css_class("dim-label")
                d.add_css_class("caption")
                col.append(d)
                box.append(col)
            else:
                box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            b.set_child(box)
            b.connect("clicked", self._close_menus)
            return b

        def custom(menu, label, widget):
            cid = f"mi{len(self._menu_items)}"
            it = Gio.MenuItem.new(label, None)
            it.set_attribute_value("custom", GLib.Variant("s", cid))
            menu.append_item(it)
            self._menu_items.append((cid, widget))

        def item(menu, label, action, icon, sub=None):
            custom(menu, label, row(label, action, icon, sub))

        def submenu(menu, label, icon, rows, on_open=None):
            """Podmenu ze strzałką ▸ – własne okienko obok (podmenu GTK nie pokazuje własnych wierszy z ikonami)."""
            b = Gtk.Button()
            b.add_css_class("flat")
            b.add_css_class("pma-menuitem")
            box = Gtk.Box(spacing=10)
            box.append(Gtk.Image(icon_name=icon))
            box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            box.append(Gtk.Image(icon_name="go-next-symbolic"))
            b.set_child(box)
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for r in rows:
                inner.append(r if isinstance(r, Gtk.Widget) else row(*r))
            # bez autohide: zagnieżdżone okienko z własnym „grabem” zawieszało całe menu (i aplikację)
            pop = Gtk.Popover(child=inner, position=Gtk.PositionType.RIGHT, has_arrow=False, autohide=False)
            pop.add_css_class("menu")
            pop.set_parent(b)
            self._subpops.append(pop)
            if on_open:
                pop.connect("show", lambda *_: on_open())

            def open_sub(*_):
                for other in self._subpops:
                    if other is not pop:
                        other.popdown()
                if not pop.get_visible():
                    pop.popup()
                parent = b.get_ancestor(Gtk.Popover)
                if parent is not None and not getattr(parent, "_pma_hooked", False):
                    parent._pma_hooked = True             # zamknięcie menu Efekty zamyka też podmenu
                    parent.connect("closed", lambda *_: [q.popdown() for q in self._subpops])
            b.connect("clicked", open_sub)
            hover = Gtk.EventControllerMotion()
            hover.connect("enter", open_sub)
            b.add_controller(hover)
            custom(menu, label, b)
        f = Gio.Menu()
        s1 = Gio.Menu()
        item(s1, tr("project_new"), "app.project-new", "document-new-symbolic")
        item(s1, tr("project_open"), "app.project-open", "folder-open-symbolic")
        self.recent_menu = Gio.Menu()
        self._fill_recent()
        s1.append_submenu(tr("menu_recent"), self.recent_menu)
        f.append_section(None, s1)
        s2 = Gio.Menu()
        item(s2, tr("project_save"), "app.project-save", "document-save-symbolic")
        item(s2, tr("project_save_as") + "…", "win.save-as", "document-save-as-symbolic")
        f.append_section(None, s2)
        sb = Gio.Menu()
        item(sb, tr("sb_title") + "…", "win.batch", "view-list-bullet-symbolic", tr("sb_menu_d"))
        f.append_section(None, sb)
        s3 = Gio.Menu()
        item(s3, tr("quit"), "app.quit", "application-exit-symbolic")
        f.append_section(None, s3)
        bar.append_submenu(tr("menu_file"), f)
        e = Gio.Menu()
        e1 = Gio.Menu()
        item(e1, tr("tl_undo"), "win.undo", "edit-undo-symbolic")
        item(e1, tr("tl_redo"), "win.redo", "edit-redo-symbolic")
        e.append_section(None, e1)
        e2 = Gio.Menu()
        for k, act, icon in (("tl_cut", "cut", "edit-cut-symbolic"), ("tl_copy", "copy", "edit-copy-symbolic"),
                             ("tl_paste", "paste", "edit-paste-symbolic"),
                             ("tl_silence", "silence", "audio-volume-muted-symbolic")):
            item(e2, tr(k), "win." + act, icon)
        e.append_section(None, e2)
        e3 = Gio.Menu()
        item(e3, tr("tl_move"), "win.tool::move", "pma-pan-symbolic")
        item(e3, tr("tl_select"), "win.tool::select", "edit-select-symbolic")
        e.append_section(None, e3)
        bar.append_submenu(tr("menu_edit"), e)
        fx = Gio.Menu()
        submenu(fx, tr("fx_scratches"), "media-playlist-shuffle-symbolic", [
            (tr("fxm_quick"), "win.fx-patterns", "weather-storm-symbolic", tr("fxm_quick_d")),
            (tr("fxm_intro"), "win.fx-intro", "audio-input-microphone-symbolic", tr("fxm_intro_d")),
            (tr("fxm_dj"), "win.fx-dj", "multimedia-equalizer-symbolic", tr("fxm_dj_d"))])
        # Mastering ▸ – style wokalu (te same co kafle w zakładce Wokal) + wyrównanie głośności
        from ..engine import vocal as V
        self._preset_marks = {}
        mrows = []
        for key in V.PRESET_ORDER:
            act = "win.fx-manual" if key == "manual" else f"win.preset::{key}"
            desc = tr("mdl_menu_d") if key == "manual" else tr(f"vp_{key}_d")
            r = row(tr("vp_" + key) + ("…" if key == "manual" else ""), act, "object-select-symbolic", desc)
            self._preset_marks[key] = r.get_child().get_first_child()
            mrows.append(r)
        sep = Gtk.Separator()
        mrows.append(sep)
        mrows.append(row(tr("level_all"), "win.level-all", "object-flip-vertical-symbolic"))

        def mark():
            for k, img in self._preset_marks.items():
                img.set_opacity(1.0 if k == self.vocal.album_preset else 0.0)
        submenu(fx, tr("fx_mastering"), "audio-speakers-symbolic", mrows, on_open=mark)
        from ..engine import vfx as VFX
        from .vfx_dialog import ICONS as VFX_ICONS
        submenu(fx, tr("vfx_menu"), "audio-x-generic-symbolic",
                [(tr("vfx_" + k) + "…", f"win.vfx::{k}", VFX_ICONS[k], tr("vfx_" + k + "_d")) for k in VFX.ORDER])
        submenu(fx, tr("fx_smartclean"), "edit-clear-all-symbolic", [
            (tr("rp_an_menu"), "win.sanalyze", "system-search-symbolic", tr("rp_an_menu_d")),
            Gtk.Separator(),
            (tr("scm_both"), "win.sc-both", "starred-symbolic", tr("scm_both_d")),
            (tr("scm_clean"), "win.sc-clean", "edit-cut-symbolic", tr("scm_clean_d")),
            (tr("scm_repair"), "win.sc-repair", "applications-engineering-symbolic", tr("scm_repair_d")),
            (tr("rp_menu"), "win.sreport", "x-office-document-symbolic", tr("rp_menu_d")),
            Gtk.Separator(),
            (tr("sb_title") + "…", "win.batch", "view-list-bullet-symbolic", tr("sb_menu_d"))])
        item(fx, tr("dr_title") + "…", "win.doctor", "dialog-information-symbolic", tr("dr_menu_d"))
        bar.append_submenu(tr("fx_menu"), fx)
        return bar

    def _close_menus(self, w):
        for q in getattr(self, "_subpops", []):
            q.popdown()
        while w is not None:
            if isinstance(w, Gtk.Popover):
                w.popdown()
            w = w.get_parent()

    def _fill_recent(self):
        m = self.recent_menu
        m.remove_all()
        items = [p for p in i18n.load_settings().get("recent", []) if os.path.exists(p)]
        sec = Gio.Menu()
        for p in items:
            it = Gio.MenuItem.new(os.path.basename(p).replace("_", "__"), None)
            it.set_action_and_target_value("win.recent", GLib.Variant("s", p))
            sec.append_item(it)
        if not items:
            sec.append(tr("menu_recent_empty"), "win.recent-none")
        m.append_section(None, sec)
        if items:
            m.append(tr("menu_recent_clear"), "win.recent-clear")

    def _add_recent(self, path):
        st = i18n.load_settings()
        lst = [path] + [p for p in st.get("recent", []) if p != path]
        st["recent"] = lst[:10]
        i18n.save_settings(st)
        self._fill_recent()

    def _clear_recent(self):
        st = i18n.load_settings()
        st["recent"] = []
        i18n.save_settings(st)
        self._fill_recent()

    def open_project(self, path=None):
        if path is None:
            dlg = Gtk.FileDialog(title=tr("project_open"))
            dlg.set_filters(self._project_filters())

            def done(d, res):
                try:
                    self.open_project(d.open_finish(res).get_path())
                except GLib.Error:
                    return
            dlg.open(self, None, done)
            return
        if self.busy:
            self.toast(tr("project_busy"))
            return
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("app") != "linux-project-mastering-audio":
                raise ValueError(tr("project_bad"))
        except (OSError, ValueError) as e:
            self.toast(f"{tr('error')}: {e}")
            return
        missing = []
        a = data.get("assistant")
        self.asst_done = a if isinstance(a, dict) else {}       # starsze projekty: brak = nic jeszcze nie zrobiono
        for page, key in ((self.vocal, "vocal"), (self.album, "album")):
            try:
                page.set_state(data.get(key) or {}, missing)
            except Exception as e:  # noqa: BLE001 – uszkodzony fragment projektu nie może wywrócić otwierania
                L.log(f"projekt: część „{key}” uszkodzona – {e}", "error", tag="project")
                self.toast(tr("project_part_bad", part=tr("tab_" + key)))
        if data.get("tab") in ("vocal", "album"):
            self.views.set_visible_child_name(data["tab"])
        self.project_path = path
        self._add_recent(path)
        self.set_title(f"{os.path.basename(path)} – {APP_NAME}")
        L.log(f"projekt otwarty: {path}", "ok", tag="project")
        self.mark_saved()
        if missing:
            d = Adw.AlertDialog(heading=tr("project_missing_title"),
                                body=tr("project_missing_body") + "\n\n" + "\n".join(missing[:12]))
            d.add_response("close", tr("close"))
            if getattr(self.vocal, "role_orphans", None):          # 1.1.0: moved vocals can be pointed to
                d.add_response("relink", tr("project_relink"))
                d.set_response_appearance("relink", Adw.ResponseAppearance.SUGGESTED)
                d.connect("response", lambda _d, r: r == "relink" and self._relink_dialog())
            d.present(self)
            self._missing_dlg = d
        else:
            self.toast(tr("project_opened", name=os.path.basename(path)))

    def _relink_dialog(self):
        dlg = Gtk.FileDialog(title=tr("project_relink"))
        f = Gtk.FileFilter()
        f.set_name(tr("project_relink"))
        for ext in ("wav", "WAV", "flac", "mp3", "m4a", "ogg", "aif", "aiff"):
            f.add_pattern("*." + ext)
        st = Gio.ListStore.new(Gtk.FileFilter)
        st.append(f)
        dlg.set_filters(st)

        def done(d, res):
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return
            paths = [files.get_item(i).get_path() for i in range(files.get_n_items())]
            n, m = self.vocal.relink(paths)
            self.toast(tr("project_relinked", n=n, m=m) if n else tr("project_relink_none"))
        dlg.open_multiple(self, None, done)

    # ------------------------------------------------------------------ niezapisane zmiany
    def _state_json(self):
        return json.dumps(dict(vocal=self.vocal.get_state(), album=self.album.get_state()), sort_keys=True,
                          default=str)

    def mark_saved(self):
        self._saved_state = self._state_json()

    def has_unsaved(self):
        empty = not (self.vocal.tracks or self.vocal.backing or self.album.tracks)
        if empty and not self.project_path:
            return False
        return self._state_json() != getattr(self, "_saved_state", None)

    def ask_save_then(self, then):
        """Niezapisane zmiany -> Zapisz / Nie zapisuj / Anuluj; potem `then()` (np. zamknięcie)."""
        d = Adw.AlertDialog(heading=tr("unsaved_title"), body=tr("unsaved_body"))
        d.add_response("cancel", tr("cancel"))
        d.add_response("discard", tr("unsaved_discard"))
        d.add_response("save", tr("project_save"))
        d.set_response_appearance("discard", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("save")
        d.set_close_response("cancel")

        def resp(_d, r):
            if r == "discard":
                then()
            elif r == "save":
                self._after_save = then
                self.save_project(self.project_path)
        d.connect("response", resp)
        d.present(self)

    def new_project(self):
        """Nowy projekt: przy niezapisanych zmianach najpierw pyta o zapis, potem czyści obie zakładki."""
        if self.busy:
            self.toast(tr("project_busy"))
            return
        if self.has_unsaved():
            self.ask_save_then(self._reset_project)
        else:
            self._reset_project()

    def _reset_project(self):
        self.asst_done = {}
        self.last_batch = None
        self.vocal.clear()
        self.album.clear()
        self.album.set_reference(None)
        self.vocal._undo.clear()
        self.vocal._redo.clear()
        self.project_path = None
        self.set_title(APP_NAME)
        self.mark_saved()
        L.log("nowy projekt", tag="project")
        self.toast(tr("project_new_done"))

    def clear_project(self):
        """Nowy, pusty projekt: czyści obie zakładki (z pytaniem, bo zmiany nie są zapisywane same)."""
        if self.busy:
            self.toast(tr("project_busy"))
            return
        d = Adw.AlertDialog(heading=tr("project_clear_title"), body=tr("project_clear_body"))
        d.add_response("cancel", tr("cancel"))
        d.add_response("save", tr("project_save"))
        d.add_response("clear", tr("project_clear"))
        d.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_default_response("cancel")

        def resp(_d, r):
            if r == "save":
                self.save_project(self.project_path)
                if not self.project_path:
                    return
            if r in ("save", "clear"):
                self.vocal.clear()
                self.album.clear()
                self.album.set_reference(None)
                self.project_path = None
                self.set_title(APP_NAME)
                self.mark_saved()
                L.log("nowy pusty projekt", tag="project")
        d.connect("response", resp)
        d.present(self)

    def _project_filters(self):
        flt = Gtk.FileFilter(name=tr("project_filter"))
        flt.add_suffix(self.PROJECT_EXT[1:])
        store = Gio.ListStore.new(Gtk.FileFilter)
        store.append(flt)
        return store

    def shutdown(self):
        self.vocal.mixer.stop()
        self.album.ab.stop()
