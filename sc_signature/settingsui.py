"""One settings window for every PC option formerly scattered through the tray."""
from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk
from typing import Dict, Optional

from . import __version__, i18n, legal, overlay
from .i18n import t
from .ui_style import ACCENT, BG, CAUTION, DIM, FG, LINE, PANEL, PANEL_HI, PROFILE_IDS


TAB_KEYS = ("tablet", "game", "overlay", "threat", "control", "diagnostics", "about")

# Kept as data so tests can guarantee that a tray cleanup did not make a setting unreachable.
SETTINGS_BY_TAB = {
    "tablet": ("tablet_link", "paired_devices", "pairing_code"),
    "overlay": ("overlay_enabled", "overlay_opacity", "overlay_position", "overlay_hold", "ui_style"),
    "threat": ("threat_enabled", "threat_levels", "threat_flashing", "threat_rules"),
    "game": ("game_folder", "telemetry", "game_channel", "screen_area", "recognition_mode", "mode_keys", "hold_on_zoom"),
    "control": ("tablet_control", "key_bindings"),
    "diagnostics": ("help_improve", "diagnostic_usage", "export_diagnostics"),
    "about": ("language", "about", "concept"),
}


def community_notice(parent, font_name: str, bg: str, wrap: int):
    import sys
    from PIL import Image, ImageTk
    from .config import bundled_dir

    directory = bundled_dir() / "fankit" if getattr(sys, "frozen", False) else bundled_dir() / "ios" / "FankitBundle" / "fankit"
    frame = tk.Frame(parent, bg=bg)
    try:
        with Image.open(directory / "made-by-the-community.png") as badge:
            size = max(60, round(parent.winfo_fpixels("48p")))
            badge.thumbnail((size, size), Image.Resampling.LANCZOS)
            photo = ImageTk.PhotoImage(badge, master=parent)
        mark = tk.Label(frame, image=photo, bg=bg)
        mark.image = photo
        mark.pack(side="right", padx=(10, 0))
    except OSError:
        tk.Label(frame, text=t("about.community"), bg=bg, fg=FG, font=(font_name, 10)).pack(side="right")
    tk.Label(frame, text=legal.TRADEMARK_NOTICE, bg=bg, fg=FG, font=(font_name, 10),
             wraplength=wrap, justify="left").pack(side="left")
    return frame


class SettingsWindow:
    """One native window. Only the selected section occupies space in the content pane."""

    def __init__(self, app, selected: Optional[str] = None) -> None:
        self.app = app
        self.win = tk.Toplevel(app.root, bg=BG)
        self.win.title(t("settings.title"))
        width = min(980, self.win.winfo_screenwidth() - 36)
        height = min(700, self.win.winfo_screenheight() - 90)
        x = max(0, (self.win.winfo_screenwidth() - width) // 2)
        y = max(24, (self.win.winfo_screenheight() - height) // 2 - 12)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.minsize(min(720, width), min(440, height))
        # Unlike the game overlay, settings are an ordinary window and may go behind other apps.
        self.win.attributes("-topmost", False)
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self._destroyed, add="+")
        self.vars: Dict[str, tk.Variable] = {}
        self.tabs: Dict[str, tk.Widget] = {}
        self.link_status = None
        self.telemetry_label = None
        self.devices_box = None
        self.bindings = None
        self.diagnostics_label = None
        self._devices_key = None

        # Native Tk controls share the same restrained instrument styling as the tablet client.
        # State is still expressed by words and control shapes, never by colour alone.
        self.win.option_add("*Entry.Background", BG)
        self.win.option_add("*Entry.Foreground", FG)
        self.win.option_add("*Entry.InsertBackground", FG)
        self.win.option_add("*Entry.Relief", "flat")
        self.win.option_add("*Spinbox.Background", BG)
        self.win.option_add("*Spinbox.Foreground", FG)

        style = ttk.Style(self.win)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        for name, background, foreground in (("Settings.TButton", PANEL_HI, FG), ("Nav.TButton", PANEL, FG),
                                            ("Selected.Nav.TButton", ACCENT, BG)):
            style.configure(name, background=background, foreground=foreground, font=(app.font_name, 10),
                            anchor="w", padding=(10, 7), borderwidth=0)
            style.map(name, background=[("active", ACCENT)], foreground=[("active", BG)])
        style.configure("TCombobox", fieldbackground=BG, background=PANEL_HI, foreground=FG,
                        arrowcolor=FG, padding=6)
        style.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)])
        style.configure("Treeview", background=BG, fieldbackground=BG, foreground=FG, rowheight=30,
                        borderwidth=0, font=(app.font_name, 10))
        style.configure("Treeview.Heading", background=PANEL_HI, foreground=DIM, relief="flat",
                        font=(app.font_name, 9, "bold"))
        style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", BG)])

        strip = tk.Frame(self.win, bg=PANEL, padx=16, pady=10)
        strip.pack(fill="x")
        tk.Label(strip, text="SC SIGNATURE", font=(app.font_name, 16, "bold"), fg=FG, bg=PANEL).pack(side="left")
        tk.Label(strip, text=f"v{__version__}", font=(app.font_name, 10), fg=DIM, bg=PANEL).pack(side="right")
        community_notice(self.win, app.font_name, BG, min(680, width - 160)).pack(side="bottom", fill="x", padx=14, pady=4)
        body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)
        rail = tk.Frame(body, bg=PANEL, padx=5, pady=8)
        rail.pack(side="left", fill="y")
        self.nav = {}
        self.selected = None
        self.stack = tk.Frame(body, bg=BG)
        self.stack.pack(fill="both", expand=True)
        builders = {"tablet": self._tablet_tab, "game": self._game_tab, "overlay": self._overlay_tab,
                    "threat": self._threat_tab, "control": self._control_tab,
                    "diagnostics": self._diagnostics_tab, "about": self._about_tab}
        self.canvases = {}
        for key in TAB_KEYS:
            nav = ttk.Button(rail, text=t(f"settings.tab.{key}"), style="Nav.TButton",
                             command=lambda key=key: self._select(key))
            nav.pack(fill="x", pady=1)
            self.nav[key] = nav
            container = tk.Frame(self.stack, bg=BG)
            self.tabs[key] = container
            canvas = tk.Canvas(container, bg=BG, highlightthickness=0)
            bar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
            bar.pack(side="right", fill="y")
            canvas.pack(fill="both", expand=True)
            self.canvases[key] = canvas
            canvas.configure(yscrollcommand=bar.set)
            page = tk.Frame(canvas, bg=BG, padx=14, pady=12)
            item = canvas.create_window(0, 0, window=page, anchor="nw")
            canvas.bind("<Configure>", lambda e, c=canvas, i=item: c.itemconfigure(i, width=e.width))
            page.bind("<Configure>", lambda _e, c=canvas: c.configure(scrollregion=c.bbox("all")))
            builders[key](page)
        self.win.bind("<MouseWheel>", self._scroll)
        self._select(selected if selected in self.tabs else "tablet")
        self.refresh()

    def _scroll(self, event) -> None:
        if isinstance(event.widget, (ttk.Combobox, ttk.Treeview)):
            return
        canvas = self.canvases[self.selected]
        if canvas.yview() != (0.0, 1.0) and event.delta:
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _select(self, key):
        if self.selected == key:
            return
        if self.selected is not None:
            self.tabs[self.selected].pack_forget()
            self.nav[self.selected].configure(style="Nav.TButton")
        self.selected = key
        self.nav[key].configure(style="Selected.Nav.TButton")
        self.tabs[key].pack(fill="both", expand=True)

    def exists(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def focus(self, selected: Optional[str] = None) -> None:
        if selected in self.tabs:
            self._select(selected)
        self.win.deiconify()
        self.win.lift()
        self.win.focus_set()

    def close(self) -> None:
        try:
            self.win.destroy()
        finally:
            if self.app._settings is self:
                self.app._settings = None

    def _destroyed(self, event) -> None:
        """Forget this controller even when Windows/Tk destroys the top-level outside close()."""
        if event.widget is self.win and self.app._settings is self:
            self.app._settings = None

    # -------------------------------------------------------------- common widgets
    def _section(self, parent, title: str, hint: str = "") -> tk.Frame:
        box = tk.Frame(parent, bg=PANEL, padx=16, pady=14, highlightbackground=LINE, highlightthickness=1)
        box.pack(fill="x", pady=(0, 12))
        title_row = tk.Frame(box, bg=PANEL)
        title_row.pack(fill="x")
        tk.Frame(title_row, bg=ACCENT, width=4, height=18).pack(side="left", padx=(0, 10))
        tk.Label(title_row, text=title.upper(), bg=PANEL, fg=FG,
                 font=(self.app.font_name, 11, "bold"), anchor="w").pack(side="left", fill="x")
        if hint:
            hint_label = tk.Label(box, text=hint, bg=PANEL, fg=DIM, wraplength=540,
                     justify="left", anchor="w", font=(self.app.font_name, 9))
            hint_label.pack(fill="x", pady=(2, 7))
            hint_label.bind("<Configure>", lambda e: hint_label.configure(wraplength=max(120, e.width - 4)))
        return box

    def _check(self, parent, key: str, text: str, value: bool, command) -> tk.Checkbutton:
        var = tk.BooleanVar(self.win, value=value)
        self.vars[key] = var
        cb = tk.Checkbutton(parent, text=text, variable=var, command=lambda: command(bool(var.get())),
                            bg=PANEL, fg=FG, selectcolor=BG,
                            activebackground=PANEL, activeforeground=FG,
                            anchor="w", font=(self.app.font_name, 10))
        cb.pack(fill="x", pady=3)
        return cb

    def _row(self, parent, label: str) -> tk.Frame:
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=4)
        tk.Label(row, text=label, width=27, bg=row.cget("bg"), fg=FG, anchor="w",
                 font=(self.app.font_name, 10)).pack(side="left")
        return row

    def _combo(self, parent, key: str, label: str, choices: Dict[str, str], current: str, command) -> None:
        row = self._row(parent, label)
        reverse = {shown: value for value, shown in choices.items()}
        var = tk.StringVar(self.win, value=choices.get(current, next(iter(choices.values()))))
        self.vars[key] = var
        box = ttk.Combobox(row, textvariable=var, values=list(choices.values()), state="readonly", width=30)
        box.pack(side="left", fill="x", expand=True)
        box.bind("<<ComboboxSelected>>", lambda _e: command(reverse[var.get()]))

    # ---------------------------------------------------------------- appearance
    def _appearance_tab(self, page) -> None:
        box = self._section(page, t("settings.appearance.title"), t("settings.appearance.hint"))
        choices = {key: t(f"settings.appearance.{key}") for key in PROFILE_IDS}
        self._combo(box, "ui_style", t("settings.appearance.style"), choices,
                    self.app.cfg.get("ui_style", "flight"), self.app.set_ui_style)
        tk.Label(box, text=t("settings.appearance.restart"), bg=PANEL, fg=CAUTION, anchor="w",
                 font=(self.app.font_name, 9, "bold")).pack(fill="x", pady=(8, 4))
    # -------------------------------------------------------------------- tablet
    def _tablet_tab(self, page) -> None:
        link = self._section(page, t("settings.tablet.link"), t("settings.tablet.link_hint"))
        self._check(link, "tablet_link", t("settings.tablet.link_enabled"),
                    self.app.tablet_link_enabled(), self.app.set_tablet_link)
        self.link_status = tk.Label(link, text="", bg=PANEL, fg=DIM, anchor="w",
                                    font=(self.app.font_name, 9))
        self.link_status.pack(fill="x", padx=(24, 0))

        devices = self._section(page, t("settings.tablet.devices"), t("settings.tablet.devices_hint"))
        self.devices_box = tk.Frame(devices, bg=PANEL)
        self.devices_box.pack(fill="x")
        ttk.Button(devices, style="Settings.TButton", text=t("settings.tablet.pair"), command=self.app.show_pairing).pack(anchor="w", pady=(7, 0))

    def _fill_devices(self) -> None:
        if not self.devices_box:
            return
        devices = self.app.hub.devices.all()
        key = tuple((device.get("id"), device.get("name"), device.get("last_seen")) for device in devices)
        if key == self._devices_key:
            return
        self._devices_key = key
        for child in self.devices_box.winfo_children():
            child.destroy()
        if not devices:
            tk.Label(self.devices_box, text=t("settings.tablet.no_devices"), bg=PANEL, fg=DIM,
                     anchor="w", font=(self.app.font_name, 10)).pack(fill="x")
            return
        for device in devices:
            row = tk.Frame(self.devices_box, bg=PANEL)
            row.pack(fill="x", pady=2)
            seen = time.strftime("%d.%m %H:%M", time.localtime(device.get("last_seen", 0)))
            tk.Label(row, text=t("settings.tablet.device_seen", name=device.get("name", t("pair.device")), seen=seen),
                     bg=PANEL, fg=FG, anchor="w", font=(self.app.font_name, 10)).pack(side="left")
            ttk.Button(row, style="Settings.TButton", text=t("settings.tablet.forget"),
                      command=lambda device_id=device["id"]: self._forget(device_id)).pack(side="right")

    def _forget(self, device_id: str) -> None:
        self.app.hub.forget_device(device_id)
        self._devices_key = None
        self._fill_devices()

    # -------------------------------------------------------------------- overlay
    def _overlay_tab(self, page) -> None:
        box = self._section(page, t("settings.overlay.title"), t("settings.overlay.hint"))
        self._check(box, "overlay_enabled", t("settings.overlay.enabled"),
                    bool(self.app.cfg["overlay"]["show"]), self.app.set_overlay_enabled)
        row = self._row(box, t("settings.overlay.opacity"))
        alpha = tk.IntVar(self.win, value=overlay.transparency_percent(self.app.cfg["overlay"]["alpha"]))
        self.vars["overlay_opacity"] = alpha
        tk.Scale(row, from_=0, to=100, orient="horizontal", variable=alpha, showvalue=True, length=310,
                 command=lambda value: self.app.set_overlay_alpha(round(float(value))), bg=PANEL, fg=FG,
                 highlightthickness=0, troughcolor=BG).pack(side="left")
        move = self._row(box, t("settings.overlay.position"))
        ttk.Button(move, style="Settings.TButton", text=t("settings.overlay.move"), command=self.app.configure_overlay_position).pack(side="left")
        hold = self._row(box, t("settings.overlay.hold"))
        hold_var = tk.DoubleVar(self.win, value=overlay.overlay_hold_s(self.app.cfg["overlay"].get("hold_s")))
        self.vars["overlay_hold"] = hold_var

        def save_hold(_event=None) -> None:
            try:
                self.app.set_overlay_hold(hold_var.get())
            except tk.TclError:
                return
        spin = tk.Spinbox(hold, from_=0, to=60, increment=1, width=7, textvariable=hold_var,
                          command=save_hold)
        spin.pack(side="left")
        spin.bind("<Return>", save_hold)
        spin.bind("<FocusOut>", save_hold)
        tk.Label(hold, text=t("settings.seconds"), bg=PANEL, fg=DIM,
                 font=(self.app.font_name, 9)).pack(side="left", padx=(6, 0))

        self._appearance_tab(page)

    def _threat_tab(self, page) -> None:
        box = self._section(page, t("settings.threat.title"))
        threat = self.app.cfg["threat_frame"]
        self._check(box, "threat_enabled", t("settings.threat.enabled"), bool(threat.get("enabled")),
                    self.app.set_threat_enabled)
        self._check(box, "threat_flashing", t("settings.threat.flashing"), bool(threat.get("flashing", True)),
                    self.app.set_threat_flashing)
        editor = self._section(page, t("settings.threat.events"), t("settings.threat.edit_hint"))
        columns = tk.Frame(editor, bg=PANEL)
        columns.pack(fill="x")
        selector = tk.Frame(columns, bg=PANEL)
        selected = tk.StringVar(self.win, value="prox.minor")
        detail = tk.Frame(columns, bg=PANEL)
        columns.columnconfigure(1, weight=1)

        def arrange(event):
            wide = event.width >= selector.winfo_reqwidth() + detail.winfo_reqwidth() + 14
            selector.grid(row=0, column=0, sticky="nw", padx=(0, 14 if wide else 0))
            if wide:
                detail.grid(row=0, column=1, sticky="new", pady=0)
            else:
                detail.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))

        columns.bind("<Configure>", arrange)
        selector.grid(row=0, column=0, sticky="nw")
        detail.grid(row=0, column=1, sticky="new")
        shapes = {s: t(f"settings.threat.shape.{s}") for s in overlay.THREAT_SHAPES}
        motions = {s: t(f"settings.threat.motion.{s}") for s in overlay.THREAT_MOTIONS}
        colors = {s: t(f"settings.threat.color.{s}") for s in overlay.THREAT_RULE_COLORS}
        widths = {0: t("settings.threat.auto")} | {n: str(n) for n in range(2, 21)}

        def edit():
            for child in detail.winfo_children():
                child.destroy()
            signal, severity = selected.get().split(".")
            rule = overlay.normalize_threat_rule(signal, threat["rules"].get(signal), severity)
            tk.Label(detail, text=t(f"settings.threat.event.{signal}.{severity}"), anchor="w", bg=PANEL,
                     fg=ACCENT, font=(self.app.font_name, 11, "bold")).pack(fill="x", pady=(2, 9))
            for field, choices in (("shape", shapes), ("motion", motions), ("color", colors), ("width", widths)):
                tk.Label(detail, text=t(f"settings.threat.{field}"), anchor="w", bg=PANEL, fg=DIM).pack(fill="x")
                widget = ttk.Combobox(detail, values=list(choices.values()), state="readonly", width=15)
                widget.current(list(choices).index(rule[field]))
                widget.pack(fill="x", pady=(0, 5))
                widget.bind("<<ComboboxSelected>>", lambda _e, f=field, w=widget, keys=tuple(choices):
                            self.app.set_threat_rule(signal, severity, f, keys[w.current()]))

        for signal in overlay.THREAT_PRIORITY:
            for severity in ("minor", "major"):
                rule = overlay.normalize_threat_rule(signal, threat["rules"].get(signal), severity)
                value = f"{signal}.{severity}"
                row = tk.Frame(selector, bg=PANEL)
                row.pack(fill="x", pady=1)
                enabled = tk.BooleanVar(self.win, value=rule[severity])
                self.vars[f"threat_{value}"] = enabled
                def toggle(s=signal, level=severity, var=enabled, key=value):
                    self.app.set_threat_rule(s, level, "show", var.get())
                    selected.set(key)
                    edit()
                tk.Checkbutton(row, variable=enabled, command=toggle, bg=PANEL, fg=FG, selectcolor=BG,
                               activebackground=PANEL).pack(side="left")
                tk.Radiobutton(row, text=t(f"settings.threat.event.{value}"), variable=selected, value=value,
                               command=edit, indicatoron=False, anchor="w", bg=PANEL, fg=FG, selectcolor=LINE,
                               activebackground=PANEL_HI, activeforeground=FG, padx=7, pady=3,
                               font=(self.app.font_name, 10)).pack(side="left", fill="x", expand=True)
        edit()

    # ----------------------------------------------------------------------- game
    def _game_tab(self, page) -> None:
        box = self._section(page, t("settings.game.title"), t("settings.game.hint"))
        setup = self._row(box, t("settings.game.folder"))
        ttk.Button(setup, style="Settings.TButton", text=t("settings.game.find_folder"), command=self.app.show_setup).pack(side="left")
        self._check(box, "telemetry", t("settings.game.telemetry"), self.app.hub.telemetry_on,
                    self.app.set_telemetry_enabled)
        self.telemetry_label = tk.Label(box, bg=PANEL, fg=FG, anchor="w", font=(self.app.font_name, 10))
        self.telemetry_label.pack(fill="x", pady=(0, 6))
        # Channel folders are discovered locally; the setting is intentionally a
        # directory name, never a full personal install path.
        try:
            from .gamesetup import find_installs
            channels = ["Auto"] + sorted({i.channel for i in find_installs()})
        except Exception:
            channels = ["Auto", "LIVE", "PTU"]
        self._combo(box, "game_channel", t("settings.game.channel"), {x: x for x in channels},
                    self.app.cfg.get("game", {}).get("channel", "Auto"), self.app.set_game_channel)
        active = self.app.hub.active_channel
        active_text = " ".join(x for x in (active.get("channel"), active.get("version")) if x) or t("tray.channel_auto")
        tk.Label(box, text=t("settings.game.channel_active", channel=active_text),
                 bg=PANEL, fg=DIM, anchor="w", font=(self.app.font_name, 10)).pack(fill="x", pady=(0, 6))
        area = self._row(box, t("settings.game.area"))
        ttk.Button(area, style="Settings.TButton", text=t("settings.game.select_area"), command=self.app.select_area).pack(side="left")

    # -------------------------------------------------------------------- control
    def _control_tab(self, page) -> None:
        box = self._section(page, t("settings.control.title"), t("settings.control.hint"))
        self._check(box, "tablet_control", t("settings.control.enabled"),
                    bool(self.app.cfg["control"]["allow"]), self.app.set_control_enabled)
        bar = tk.Frame(box, bg=PANEL)
        bar.pack(fill="x", pady=(8, 5))
        tk.Label(bar, text=t("settings.control.bindings"), bg=PANEL, fg=FG,
                 font=(self.app.font_name, 10, "bold")).pack(side="left")
        ttk.Button(bar, style="Settings.TButton", text=t("settings.control.reload"), command=self._reload_bindings).pack(side="right")
        ttk.Button(bar, style="Settings.TButton", text=t("settings.control.log"), command=self.app.show_command_log).pack(
            side="right", padx=(0, 7))
        self.bindings = ttk.Treeview(box, columns=("button", "key", "source"), show="headings", height=10)
        self.bindings.heading("button", text=t("settings.control.button"))
        self.bindings.heading("key", text=t("settings.control.key"))
        self.bindings.heading("source", text=t("settings.control.source"))
        self.bindings.column("button", width=310)
        self.bindings.column("key", width=170)
        self.bindings.column("source", width=120)
        self.bindings.pack(fill="both", expand=True)
        self._fill_bindings()

    def _reload_bindings(self) -> None:
        self.app.hub.controller.reload(force=True)
        self.app.hub.publish_controls()
        self._fill_bindings()

    def _fill_bindings(self) -> None:
        if not self.bindings:
            return
        children = self.bindings.get_children()
        if children:
            self.bindings.delete(*children)
        for group in self.app.hub.controller.catalogue()["groups"]:
            for button in group["buttons"]:
                source = {"yours": t("settings.control.yours"), "mouse": t("settings.control.mouse")}.get(
                    button["source"], t("settings.control.default"))
                key = button["binding"] if button["bound"] else (
                    t("settings.control.mouse_key") if button["source"] == "mouse" else t("settings.control.unbound"))
                if button["source"] == "game":
                    key, source = t("settings.control.game"), t("settings.control.direct")
                self.bindings.insert("", "end", values=(t(f"action.{button['action']}"), key, source))

    def _diagnostics_tab(self, page) -> None:
        diagnostics = self._section(
            page, t("settings.diagnostics.title"), t("settings.diagnostics.hint"))
        self._check(diagnostics, "help_improve", t("settings.diagnostics.help_improve"),
                    self.app.help_improve_enabled(), self.app.set_help_improve_enabled)
        tk.Label(diagnostics, text=t("settings.diagnostics.help_hint"), bg=PANEL, fg=DIM,
                 wraplength=700, justify="left", anchor="w", font=(self.app.font_name, 9)).pack(fill="x", padx=(24, 0))
        row = tk.Frame(diagnostics, bg=PANEL)
        row.pack(fill="x", pady=(7, 0))
        self.diagnostics_label = tk.Label(row, text="", bg=PANEL, fg=DIM, anchor="w",
                                          font=(self.app.font_name, 9))
        self.diagnostics_label.pack(side="left", fill="x", expand=True)
        ttk.Button(diagnostics, style="Settings.TButton", text=t("tray.export"),
                   command=self.app.save_diagnostics).pack(anchor="w", pady=(8, 0))

    def _about_tab(self, page) -> None:
        language = self._section(page, t("settings.about.language"))
        choices = {code: t(f"lang.{code}") for code in i18n.available_languages()}
        self._combo(language, "language", t("settings.about.language_label"), choices,
                    self.app.cfg.get("language", "en"), self.app.set_language)
        about = self._section(page, t("settings.about.title"))
        tk.Label(about, text=t("settings.about.version", version=__version__), bg=PANEL, fg=FG,
                 font=(self.app.font_name, 12, "bold"), anchor="w").pack(fill="x")
        tk.Label(about, text=t("settings.about.text"), bg=PANEL, fg=DIM, wraplength=830,
                 justify="left", anchor="w", font=(self.app.font_name, 10)).pack(fill="x", pady=(8, 0))
        tk.Label(about, text=t("settings.about.credits"), bg=PANEL, fg=DIM, wraplength=560, anchor="w",
                 justify="left", font=(self.app.font_name, 10)).pack(fill="x", pady=4)
        tk.Label(about, text=t("settings.about.terms"), bg=PANEL, fg=FG, wraplength=560, anchor="w",
                 justify="left", font=(self.app.font_name, 10)).pack(fill="x", pady=4)
        tk.Label(about, text=legal.FANKIT_DISCLAIMER, bg=PANEL, fg=FG, wraplength=560, anchor="w",
                 justify="left", font=(self.app.font_name, 10)).pack(fill="x", pady=4)
        source = tk.Label(about, text=legal.SOURCES, bg=PANEL, fg=ACCENT, wraplength=560, anchor="w",
                          justify="left", font=(self.app.font_name, 10))
        source.pack(fill="x", pady=4)
        ttk.Button(about, style="Settings.TButton", text=t("settings.about.concept"), command=self._concept).pack(anchor="w", pady=(8, 0))

    def _concept(self):
        dialog = tk.Toplevel(self.win, bg=BG, padx=20, pady=18)
        dialog.title(t("settings.about.concept"))
        dialog.transient(self.win)
        dialog.attributes("-topmost", False)
        dialog.bind("<Escape>", lambda _e: dialog.destroy())
        tk.Label(dialog, text=t("concept.flag"), bg=BG, fg=CAUTION, font=(self.app.font_name, 16, "bold"),
                 wraplength=500, justify="left").pack(anchor="w")
        tk.Label(dialog, text=t("concept.body"), bg=BG, fg=FG, justify="left", wraplength=480,
                 font=(self.app.font_name, 11)).pack(anchor="w", pady=14)
        tk.Label(dialog, text=t("concept.sample"), bg=PANEL, fg=ACCENT, padx=12, pady=10, justify="left",
                 font=(self.app.font_name, 12, "bold")).pack(fill="x", pady=(0, 12))
        ttk.Button(dialog, style="Settings.TButton", text=t("concept.close"), command=dialog.destroy).pack(anchor="e")

    def _clear_failure_frames(self) -> None:
        self.app.clear_failure_frames()
        if self.diagnostics_label:
            self.diagnostics_label.configure(text=self.app.failure_frames_status())

    # --------------------------------------------------------------------- refresh
    def refresh(self) -> None:
        if not self.exists():
            return
        if self.link_status:
            self.link_status.configure(text=self.app.tablet_link_status())
        if "tablet_link" in self.vars:
            self.vars["tablet_link"].set(self.app.tablet_link_enabled())
        if self.telemetry_label:
            status = self.app.hub.telemetry.status
            if status not in ("off", "connecting", "live", "ended", "unavailable", "unauthenticated", "demo"):
                status = "error"
            self.telemetry_label.configure(text=t(f"settings.telemetry.{status}"))
        if self.diagnostics_label:
            self.diagnostics_label.configure(text=self.app.failure_frames_status())
        if "help_improve" in self.vars:
            self.vars["help_improve"].set(self.app.help_improve_enabled())
        if "tablet_control" in self.vars:           # also switched from the tray menu
            self.vars["tablet_control"].set(bool(self.app.cfg["control"]["allow"]))
        self._fill_devices()

