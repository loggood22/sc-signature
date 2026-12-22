"""Windows client: tray icon + small always-on-top overlay.

Reads a screen rectangle, recognises the signature number, shows what it
is. Optionally reads the game's local telemetry stream and serves both to
the iPad app / a browser on the LAN. Never sends anything to the game.
"""
from __future__ import annotations

import argparse
import queue
import sys
import threading
import time
from pathlib import Path
import tkinter as tk
from typing import Any, Callable, Dict, Optional

from . import __version__, capture, i18n, overlay as overlay_window
from .config import DEFAULTS, Config, app_dir, data_dir, signatures_path
from .hub import Hub
from .i18n import t
from .matcher import load_table
from .ocr import Reader, make_reader, plausibility
from .scanner import MODES, DemoScans, ScanWorker
from .selector import pick_region
from .ui_style import ACCENT, BG, DIM, FG

BTN = DIM
BTN_HOVER = ACCENT
FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"

# Ten visible entries: scanner reference and the blueprint library are direct destinations.
TRAY_ITEM_KEYS = ("tablet_link", "control", "channel", "overlay", "threat", "settings", "blueprints", "reference", "export", "quit")



def _journal(text: str) -> None:
    try:
        from . import journal
        journal.write(text)
    except Exception:
        pass


def tray_action(ui_queue, callback):
    """pystray calls actions with ``(icon, item)``; enqueue the Tk callback on its own thread."""
    def action(_icon=None, _item=None):
        ui_queue.put(callback)
    return action


def pairing_needed(requested: bool, link_enabled: bool, paired_devices) -> bool:
    """Open the pairing window when asked to, or at start when the link is on and no device is paired."""
    return bool(requested or (link_enabled and not paired_devices))


def diagnostics_archive_items(help_improve: bool, frame_count: int) -> tuple[str, ...]:
    """Localized preview rows for the one archive; kept pure so privacy wording is testable."""
    items = [t("diag.preview.summary")]
    if help_improve:
        items += [t("diag.preview.journals"), t("diag.preview.frames", count=max(0, int(frame_count)))]
    else:
        items.append(t("diag.preview.no_logs"))
    return tuple(items)



TRAY_ICON_SIZES = (16, 20, 24, 32, 40, 48)


def tray_icon_size() -> int:
    """The tray's own icon size at the current display scaling (16 at 100 %, 20 at 125 %, 24 at 150 %, ...)."""
    try:
        import ctypes
        size = int(ctypes.windll.user32.GetSystemMetrics(49))   # SM_CXSMICON
    except Exception:
        size = 16
    return size if size > 0 else 16


def tray_icon_image(Image, size: int | None = None):
    """The radar mark drawn for exactly this size (tools/icon/mark.py), so Windows never rescales it into mush."""
    want = size or tray_icon_size()
    pick = min(TRAY_ICON_SIZES, key=lambda s: (s < want, abs(s - want)))
    img = Image.open(Path(__file__).parent / "icons" / f"tray-{pick}.png").convert("RGBA")
    return img if img.size == (want, want) else img.resize((want, want), Image.LANCZOS)

class App:
    def __init__(self, cfg: Config, demo: bool = False, ocr_backend: Optional[str] = None,
                 overlay_api=None, threat_demo: Optional[str] = None,
                 language_override: Optional[str] = None) -> None:
        self.cfg = cfg
        self.demo = demo
        # --lang is explicitly "for this run": never put it in Config, where an unrelated later
        # save (for example a paired-device last-seen update) could persist the temporary language.
        i18n.set_language(language_override or cfg.get("language", "en"))
        self.ocr_engine = ""      # what the scanner reported ("OCR: <engine>"), for the diagnostics
        self.ocr_backend = ocr_backend or cfg["ocr_backend"]
        self.table = load_table(signatures_path())
        self.hub = Hub(cfg)
        self._blueprints = None
        self.ui_queue: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.status = ""
        self.tray = None
        self._overlay_adjusting = False
        self._overlay_policy = None
        self._overlay_api = overlay_api
        self._overlay_hotkey = None
        self._overlay_warning = ""
        self._overlay_geometry_key = None
        self._overlay_text = overlay_window.OverlayText()
        self._overlay_focus = overlay_window.FocusGrace()
        self._threat_frame = None
        self._threat_demo = threat_demo
        self._threat_debug: Dict[str, Any] = {"state": "not initialized"}
        self._threat_debug_key = None
        self._settings = None
        self._diagnostics_busy = False
        self._refresh_lock = threading.Lock()
        self._refresh_pending = False
        self._last_refresh = float("-inf")
        self.font_name = FONT

        self.root = tk.Tk()
        if sys.platform == "win32":
            try:   # every window (settings, pairing, dialogs) gets the radar mark instead of Tk's feather
                self.root.iconbitmap(default=str(Path(__file__).parent / "icons" / "scsig.ico"))
            except tk.TclError:
                pass
        self._overlay_fixed = overlay_window.fixed_overlay_size(   # needs the Tk root: real font metrics
            self.table, int(cfg["max_count"]), int(cfg["overlay"]["font_size"]), measure=self._measure_plaque)
        if sys.platform == "win32":
            # Create the HWND hidden: native styles and capture exclusion are applied before first display.
            self.root.withdraw()
        self.root.title("SC Signature")
        self.root.overrideredirect(True)
        # Not over the game unless the owner asks for it ("Overlay on screen" in the tray menu).
        self.root.attributes("-topmost", sys.platform == "win32" and bool(cfg["overlay"]["show"]))
        if sys.platform == "win32":
            try:
                self.root.attributes("-alpha", overlay_window.clamp_alpha(cfg["overlay"]["alpha"]))
            except tk.TclError:
                pass
        self.root.configure(bg=BG)
        self.root.geometry("+80+80")
        self._build()
        self._init_overlay_window()
        self._init_threat_frame_window()

        self.worker = ScanWorker(cfg, self.table, self._reader, self._from_thread(self.hub.on_scan),
                                 self._from_thread(self._set_status))
        self.hub.listeners.append(lambda what: self._request_refresh())
        self.hub.listeners.append(lambda what: what == "connected" and self.ui_queue.put(self._on_device_connected))
        self._pair_win = None
        # Telemetry context helps order scanner candidates; no specialist HUD panel is read.
        self.worker.on_seen = self._from_thread(self.hub.signature_seen)
        self.worker.context_source = lambda: (self.hub.telemetry.snapshot() if self.hub.telemetry_on else None, None)
        self.demo_scans = None

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        size = int(self.cfg["overlay"]["font_size"])
        f = tk.Frame(self.root, bg=BG, padx=14, pady=10)
        f.pack(fill="both", expand=True)
        self.frame = f
        self.lbl_main = tk.Label(f, text="", bg=BG, fg=FG,
                                 font=(FONT, size, "bold"), anchor="center", justify="center")  # owner 23.11: centred
        self.lbl_main.pack(fill="both", expand=True)
        self.lbl_adjust = tk.Label(f, text="", bg=BG, fg=FG, font=(FONT, 10, "bold"), anchor="w")
        self.lbl_status = tk.Label(f, text="", bg=BG, fg=DIM, font=(FONT, 9), anchor="w")
        self.lbl_status.pack(fill="x", pady=(6, 0))
        self.lbl_link = tk.Label(f, text="", bg=BG, fg=FG, font=(FONT, 10), anchor="w")
        self.lbl_link.pack(fill="x")
        bar = tk.Frame(f, bg=BG)
        bar.pack(fill="x", pady=(4, 0))
        self.bar = bar
        self.btn_settings = self._button(bar, "⚙", self.show_settings)
        self._button(bar, "ORES", self.open_reference)
        for w in (f, self.lbl_main, self.lbl_adjust, self.lbl_status):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        self.root.bind("<Escape>", lambda e: self.quit())
        self.root.bind("r", lambda e: self.select_area())
        self.root.bind("m", lambda e: self.cycle_mode())
        if sys.platform == "win32":
            # The in-game plaque remains exactly one information line. Settings are opened from the tray;
            # the gear is the sole control on the development/non-overlay plaque.
            self.lbl_status.pack_forget()
            self.lbl_link.pack_forget()
            self.bar.pack_forget()

    def _init_overlay_window(self) -> None:
        """Apply Win32 styles after Tk has created its native top-level window."""
        if sys.platform != "win32" and self._overlay_api is None:
            return
        try:
            self.root.update_idletasks()
            api = self._overlay_api or overlay_window.WindowsApi()
            self._overlay_policy = overlay_window.make_policy(
                self.root.winfo_id(), self.cfg["overlay"]["alpha"], api=api)
            self._overlay_api = api
            self._overlay_hotkey = overlay_window.PassiveHotkey(
                self.cfg["overlay"].get("hotkey", "Ctrl+Shift+O"), api.key_down)
            if self._overlay_policy and not self._overlay_policy.affinity_ok:
                self._overlay_warning = self._overlay_policy.warning
        except Exception as e:
            self._overlay_warning = f"native overlay unavailable: {type(e).__name__}: {e}"

    def _init_threat_frame_window(self) -> None:
        """Create the separate HWND hidden, then apply click-through/capture policy before first display."""
        if sys.platform != "win32" or self._overlay_api is None:
            return
        try:
            self._threat_frame = overlay_window.ThreatFrameWindow(self.root, self._overlay_api)
            if not self._threat_frame.policy.affinity_ok:
                self._overlay_warning = self._threat_frame.policy.warning
        except Exception as e:
            self._threat_frame = None
            self._overlay_warning = f"threat frame unavailable: {type(e).__name__}: {e}"

    def _overlay_capture_rects(self):
        """Every current OCR rectangle, used only by the old-Windows affinity fallback."""
        out = [capture.resolve_region(self.cfg)]
        return out

    def _overlay_tick(self) -> None:
        """Hotkey, exact-HWND focus gating and resolution-aware placement."""
        if not self._overlay_api:
            return
        try:
            self._refresh_overlay()
            if self._overlay_hotkey and self._overlay_hotkey.poll():
                self.toggle_overlay()
            game = capture.game_rect()
            threat_game = capture.game_window_rect()
            game_hwnd = capture.game_hwnd()
            foreground = self._overlay_api.foreground()
            if game and not self._overlay_adjusting and self._overlay_policy:
                self.root.update_idletasks()
                size = self._overlay_fixed
                key = (tuple(game.get(k) for k in ("left", "top", "width", "height")), size,
                       self.cfg["overlay"].get("anchor"), self.cfg["overlay"].get("x_pct"),
                       self.cfg["overlay"].get("y_pct"), self._overlay_policy.affinity_ok)
                if key != self._overlay_geometry_key:
                    if self._overlay_policy.affinity_ok:
                        x, y = overlay_window.position_for(game, size, self.cfg["overlay"])
                    else:
                        x, y = overlay_window.safe_position(
                            game, size, self.cfg["overlay"], self._overlay_capture_rects())
                    self.root.geometry(f"{size[0]}x{size[1]}" + overlay_window.tk_geometry((x, y)))
                    self._overlay_geometry_key = key
            recent_game_focus = self._overlay_focus.allows(game_hwnd, foreground)
            focus_allowed = self._overlay_api.same_process(game_hwnd, foreground) if foreground else recent_game_focus
            adjusting_here = bool(self._overlay_adjusting and self._overlay_policy and (
                focus_allowed or self._overlay_api.same_process(self._overlay_policy.hwnd, foreground)))
            visible = bool(self._overlay_policy) and overlay_window.should_show(
                bool(self.cfg["overlay"]["show"]), adjusting_here, game_hwnd, foreground,
                self._overlay_text.visible, focus_allowed)
            shown = self.root.state() != "withdrawn"
            if visible and not shown:
                self.root.deiconify()
                self._overlay_policy.apply(self.cfg["overlay"]["alpha"], self._overlay_adjusting)
            elif not visible and shown:
                self.root.withdraw()
            self._threat_frame_tick(threat_game, game_hwnd, foreground)
            # The compact name plaque remains a separate window and stays above the thin frame if they meet.
            if visible and self._overlay_policy:
                self._overlay_policy.api.set_topmost(self._overlay_policy.hwnd)
        except Exception as e:
            self._overlay_warning = f"overlay update failed: {type(e).__name__}: {e}"
        finally:
            self.root.after(80, self._overlay_tick)

    def _threat_frame_tick(self, game, game_hwnd, foreground) -> None:
        if not self._threat_frame:
            self._record_threat_debug({"state": "window unavailable", "error": self._overlay_warning or "none"})
            return
        if not self._threat_frame.policy.affinity_ok:
            # A full-window frame has no safe fallback position. Fail closed so local OCR never sees it.
            self._threat_frame.hide()
            self._record_threat_debug({
                "state": "capture exclusion failed",
                "error": self._threat_frame.policy.warning or "unknown",
            })
            return
        available = self._threat_demo is not None or self.hub.telemetry_on
        telemetry = self.hub.telemetry.snapshot() if self.hub.telemetry_on else None
        presentation = (overlay_window.demo_threat_presentation(self._threat_demo)
                        if self._threat_demo is not None else overlay_window.threat_presentation(
                            telemetry, self.cfg["threat_frame"].get("rules")))
        enabled = self._threat_demo is not None or bool(self.cfg["threat_frame"].get("enabled"))
        # In windowed mode Star Citizen can focus another top-level HWND owned by the same
        # StarCitizen.exe process.  Treat it as game focus, but still hide over every other app.
        focus_allowed = self._overlay_api.same_process(game_hwnd, foreground)
        visible = overlay_window.threat_should_show(
            enabled, available, presentation, game_hwnd, foreground, focus_allowed)
        debug = {
            "state": "visible" if visible and game and presentation is not None else "hidden",
            "enabled": enabled,
            "telemetry": available,
            "alert": ",".join(presentation.active) if presentation else "none",
            "level": presentation.level if presentation else "none",
            "game rectangle": bool(game),
            "game window": bool(game_hwnd),
            "foreground window": bool(foreground),
            "game process focused": focus_allowed,
            "frame capture exclusion": self._threat_frame.policy.affinity_ok,
            "capture exclusion warning": self._threat_frame.policy.warning or "none",
        }
        self._record_threat_debug(debug)
        if not visible or not game or presentation is None:
            self._threat_frame.hide()
            return
        self._threat_frame.update(
            game, presentation, overlay_window.threat_accent(telemetry),
            bool(self.cfg["threat_frame"].get("flashing", True)), time.monotonic())

    def _record_threat_debug(self, state: Dict[str, Any]) -> None:
        """Keep one privacy-safe decision snapshot and journal only state changes."""
        self._threat_debug = state
        key = tuple(sorted((str(k), str(v)) for k, v in state.items()))
        if key == self._threat_debug_key:
            return
        self._threat_debug_key = key
        try:
            from . import journal
            journal.write("threat " + " | ".join(f"{k}={v}" for k, v in state.items()))
        except Exception:
            pass

    def _button(self, parent, text, cmd):
        b = tk.Label(parent, text=text, bg=BG, fg=BTN, font=(FONT, 9), cursor="hand2", padx=4)
        b.pack(side="left", padx=(0, 8))
        b.bind("<Button-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.configure(fg=BTN_HOVER))
        b.bind("<Leave>", lambda e: b.configure(fg=BTN))
        return b

    def _drag_start(self, e):
        if sys.platform == "win32" and not self._overlay_adjusting:
            return
        self._dx, self._dy = e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()

    def _drag_move(self, e):
        if sys.platform == "win32" and not self._overlay_adjusting:
            return
        self.root.geometry(overlay_window.tk_geometry((e.x_root - self._dx, e.y_root - self._dy)))

    def _drag_end(self, e):
        if sys.platform == "win32" and not self._overlay_adjusting:
            return
        game = capture.game_rect()
        if game:
            placed = overlay_window.placement_for(game, {
                "left": self.root.winfo_x(), "top": self.root.winfo_y(),
                "width": self.root.winfo_width(), "height": self.root.winfo_height(),
            })
            self.cfg["overlay"].update(placed)
        self.cfg.save()
        self._overlay_geometry_key = None
        if self._overlay_adjusting:
            self._finish_overlay_adjustment()

    def _refresh_overlay(self) -> None:
        """Refresh only local overlay content. Device-link state is intentionally not an input."""
        view = overlay_window.overlay_text(self.hub.scan, None,
                                           hold_s=self.cfg["overlay"].get("hold_s", 8.0))
        if view == self._overlay_text:
            return
        self._overlay_text = view
        self._set_overlay_main(view.main)

    def _refresh(self) -> None:
        self._refresh_overlay()
        # Connection told by word and shape: filled dot = device connected, ring = waiting, dash = off
        self.lbl_link.configure(text=self.tablet_link_status())
        last = next(iter(self.hub.controller.log), None)
        ctl = t("ctl.on") if self.cfg["control"]["allow"] else t("ctl.off")
        if last:
            ctl += " \u00b7 " + t("ctl.last", label=("\u2713 " if last["ok"] else "\u2717 ") + last["label"])
        self.lbl_status.configure(text=(self.status + "   " if self.status else "") + ctl)
        current = self._settings
        if current:
            try:
                if current.exists():
                    current.refresh()
                elif self._settings is current:
                    self._settings = None
            except tk.TclError:
                if self._settings is current:
                    self._settings = None
        self._update_tray()

    REFRESH_EVERY_S = 0.25

    def _request_refresh(self) -> None:
        """Any thread: refresh the tray, plaque and Settings soon, at most once per REFRESH_EVERY_S.

        Hub events (HUD versions, scans, clients) can arrive many times a second; each full refresh
        rebuilds the tray menu and, with Settings open, counts the saved failure frames on disk."""
        with self._refresh_lock:
            if self._refresh_pending:
                return
            self._refresh_pending = True
        self.ui_queue.put(self._schedule_refresh)

    def _schedule_refresh(self) -> None:
        wait = self.REFRESH_EVERY_S - (time.monotonic() - self._last_refresh)
        self.root.after(int(max(0.0, wait) * 1000), self._run_refresh)

    def _run_refresh(self) -> None:
        with self._refresh_lock:
            self._refresh_pending = False
        self._last_refresh = time.monotonic()
        self._refresh()

    def _set_status(self, text: str) -> None:
        if text.startswith("OCR: "):
            self.ocr_engine = text[5:]
        self.status = text
        self._refresh()

    def _from_thread(self, fn: Callable[..., Any]) -> Callable[..., None]:
        def wrapper(*a):
            self.ui_queue.put(lambda: fn(*a))
        return wrapper

    def _drain(self) -> None:
        """Run what other threads queued for Tk. One failing callback must never stop the pump: scan
        results for the tablet travel through this queue too."""
        try:
            for _ in range(500):                  # bounded: the Tk loop gets its turn even under a flood
                try:
                    callback = self.ui_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    callback()
                except Exception as e:
                    _journal(f"ui callback failed: {type(e).__name__}: {e}")
        finally:
            try:
                self.root.after(100, self._drain)
            except tk.TclError:
                pass                              # the window is gone: the program is quitting

    # ------------------------------------------------------------- actions
    def tablet_link_enabled(self) -> bool:
        return self.hub.server is not None or self.hub.reverse is not None

    def tablet_link_status(self) -> str:
        names = self.hub.connected_device_names
        if names:
            return "\u25cf  " + t("tray.tablet_connected", names=", ".join(names))
        if self.tablet_link_enabled():
            return "\u25cb  " + t("tray.tablet_on")
        return "\u2013  " + t("tray.tablet_off")

    def _tray_tablet_text(self) -> str:
        names = self.hub.connected_device_names
        if names:
            return t("tray.tablet_link_connected", names=", ".join(names))
        return t("tray.tablet_link_state", status=t("state.on") if self.tablet_link_enabled() else t("state.off"))

    def set_tablet_link(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.cfg["lan"]["link_enabled"] = enabled
        if enabled and not self.tablet_link_enabled():
            error = self.hub.start_lan()
            if error:
                self._set_status(t("status.lan_error", error=error))
        elif not enabled and self.tablet_link_enabled():
            self.hub.stop_lan()
        self.cfg.save()
        self._refresh()

    def select_area(self) -> None:
        was_shown = self.root.state() != "withdrawn"
        self.root.withdraw()

        def done(region):
            if was_shown:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
            if region:
                self.cfg["region_rel"] = capture.abs_to_rel(region, capture.monitors())
                self.cfg["region"] = None
                self.cfg.save()
                self._overlay_geometry_key = None
                self.worker.reset()
                self._set_status(t("status.area_set", width=region["width"], height=region["height"],
                                   left=region["left"], top=region["top"]))
        self.root.after(150, lambda: pick_region(self.root, capture.virtual_screen(), done))

    def cycle_mode(self) -> None:
        i = MODES.index(self.cfg["mode"]) if self.cfg["mode"] in MODES else 0
        self.cfg["mode"] = MODES[(i + 1) % len(MODES)]
        self.cfg.save()
        if self.hub.scan:
            self.hub.reclassify_scan(self.worker.evaluate(self.hub.scan["value"]))
        self._refresh()

    def toggle_lan(self) -> None:
        self.set_tablet_link(not self.tablet_link_enabled())

    def toggle_telemetry(self) -> None:
        if self.hub.telemetry_on:
            self.hub.stop_telemetry()
            self.cfg["telemetry"]["enabled"] = False
        else:
            self.hub.start_telemetry(demo=self.demo)
            self.cfg["telemetry"]["enabled"] = True
        if not self.demo:
            self.cfg.save()
        self._refresh()

    def set_telemetry_enabled(self, enabled: bool) -> None:
        if bool(enabled) != self.hub.telemetry_on:
            self.toggle_telemetry()

    def show_settings(self, tab: Optional[str] = None) -> None:
        from .settingsui import SettingsWindow
        current = self._settings
        if current and current.exists():
            try:
                current.focus(tab)
                return
            except tk.TclError:
                # The native window can disappear between winfo_exists() and focus() (notably when
                # closing it and immediately choosing Settings from the tray). Recreate it below.
                pass
        self._settings = None
        try:
            self._settings = SettingsWindow(self, tab)
        except Exception:
            self._settings = None
            raise

    def show_blueprints(self) -> None:
        """A first-class PC destination; it must not be hidden in Settings."""
        from .blueprintsui import BlueprintsWindow
        if self._blueprints and self._blueprints.exists():
            self._blueprints.focus()
            return
        self._blueprints = BlueprintsWindow(self)

    def open_reference(self, name: Optional[str] = None) -> None:
        self.show_blueprints()
        if name is None:
            candidates = (self.hub.scan or {}).get("candidates") or []
            name = candidates[0].get("name", "") if candidates else ""
        if name:
            self._blueprints.open_reference(name)
        else:
            self._blueprints._set_mode("reference")

    def set_ui_style(self, style: str) -> None:
        from .ui_style import PROFILE_IDS
        self.cfg["ui_style"] = style if style in PROFILE_IDS else "flight"
        self.cfg.save()
        self._set_status(t("status.ui_restart"))

    def _window(self, title: str):
        win = tk.Toplevel(self.root, bg=BG, padx=18, pady=14)
        win.title(title)
        win.attributes("-topmost", False)
        win.bind("<Escape>", lambda e: win.destroy())
        return win

    def _tell(self, title: str, text: str) -> None:
        """A message that is seen also in tray mode (the overlay with its status line is usually hidden)."""
        win = self._window(title)
        tk.Label(win, text=text, bg=BG, fg=FG, font=(FONT, 10), wraplength=420, justify="left").pack(anchor="w")

    def _measure_plaque(self, text: str) -> int:
        """Pixel width of `text` in the plaque font, as Windows actually draws it (display scaling included)."""
        bitmap = overlay_window.overlay_label_bitmap(
            text, int(self.cfg["overlay"]["font_size"]), FG, BG, self._tk_pixels_per_point())
        if bitmap is not None:
            return bitmap.width
        import tkinter.font as tkfont
        size = int(self.cfg["overlay"]["font_size"])
        return tkfont.Font(root=self.root, family=FONT, size=size, weight="bold").measure(text)

    def _tk_pixels_per_point(self) -> float:
        try:
            return float(self.root.tk.call("tk", "scaling"))
        except (AttributeError, tk.TclError, TypeError, ValueError):
            return 4.0 / 3.0

    def _set_overlay_main(self, text: str) -> None:
        bitmap = overlay_window.overlay_label_bitmap(
            text, int(self.cfg["overlay"]["font_size"]), FG, BG, self._tk_pixels_per_point()) if text else None
        if bitmap is None:
            self._overlay_main_image = None
            self.lbl_main.configure(text=text, image="")
            return
        try:
            from PIL import ImageTk
            self._overlay_main_image = ImageTk.PhotoImage(bitmap)
            self.lbl_main.configure(text="", image=self._overlay_main_image)
        except Exception:
            self._overlay_main_image = None
            self.lbl_main.configure(text=text, image="")

    def show_pairing(self) -> None:
        """Pair a new device. The window shows the code (a new one by itself every 2 minutes) and, large,
        this PC's address to type on the phone if the phone does not find the PC. It says "Connected:
        <device>" only after that device logged in and received its first data, over either transport."""
        if self._pair_win is not None and self._pair_win.winfo_exists():
            self._pair_win.destroy()
        if not self.tablet_link_enabled():
            err = self.hub.start_lan()
            if not self.tablet_link_enabled():
                self._set_status(t("status.lan_error", error=err))
                self._tell(t("tell.link_off_title"), t("tell.link_off", error=err))
                return
            self.cfg["lan"]["link_enabled"] = True
            self.cfg.save()
        code = self.hub.open_pairing()
        if not code:
            return
        from .pairing import show_code
        win = self._window(t("pair.title"))
        self._pair_win = win
        win.opened_at = time.time()
        tk.Label(win, text=t("pair.how"), bg=BG, fg=DIM, font=(FONT, 10), wraplength=460,
                 justify="left").pack(anchor="w")
        code_label = tk.Label(win, text=show_code(code), bg=BG, fg=FG, font=(FONT, 34, "bold"))
        code_label.pack(anchor="w", pady=(2, 0))
        left = tk.Label(win, text="", bg=BG, fg=DIM, font=(FONT, 10))
        left.pack(anchor="w")
        tk.Label(win, text=t("pair.address_how"), bg=BG, fg=DIM, font=(FONT, 10), wraplength=460,
                 justify="left").pack(anchor="w", pady=(14, 0))
        addresses = self.hub.lan_addresses()
        tk.Label(win, text="\n".join(addresses) if addresses else t("pair.no_address"), bg=BG, fg=FG,
                 font=(FONT, 22 if addresses else 11, "bold"), justify="left").pack(anchor="w", pady=(2, 0))
        result = tk.Label(win, text="", bg=BG, fg=FG, font=(FONT, 14, "bold"), wraplength=460, justify="left")
        result.pack(anchor="w", pady=(14, 0))
        win.result = result
        win.code_label = code_label

        def tick():
            if not win.winfo_exists() or getattr(win, "done", False):
                return
            if self.hub.pairing.is_open:
                left.configure(text=t("pair.valid", seconds=self.hub.pairing.seconds_left()))
            elif self.hub.pairing.closed_reason != "paired":
                # Ran out (time or wrong tries): the next code appears by itself, nothing to press.
                fresh = self.hub.open_pairing()
                if fresh:
                    code_label.configure(text=show_code(fresh))
                    left.configure(text=t("pair.valid", seconds=self.hub.pairing.seconds_left()))
            win.after(500, tick)

        def closing():
            self.hub.close_pairing()
            win.destroy()
        win.protocol("WM_DELETE_WINDOW", closing)
        win.bind("<Escape>", lambda e: closing())
        tick()

    def _on_device_connected(self) -> None:
        """A device really got its first data; the pairing window names it if it is the one just paired."""
        win = self._pair_win
        if win is None or not win.winfo_exists():
            return
        dev_id = self.hub.last_connected
        row = next((d for d in self.hub.devices.all() if str(d.get("id")) == dev_id), None)
        if row is None or float(row.get("paired", 0)) < getattr(win, "opened_at", 0.0) - 1:
            return                     # an already paired device came back; this window waits for the new one
        win.done = True
        self.hub.close_pairing()
        win.code_label.configure(fg=DIM)
        win.result.configure(text="\u2713 " + t("pair.done", name=row.get("name") or t("pair.device")) + "\n"
                             + t("pair.done_close"), fg=FG)

    def show_setup(self) -> None:
        from .gamesetup import SetupState, state_path
        from .setupui import run_setup_window
        try:
            results = run_setup_window(SetupState(state_path()), parent=self.root, language=i18n.current(),
                                       config=self.cfg)
        except Exception as exc:
            # Setup is an auxiliary window. A Windows/UAC failure must never terminate the bridge,
            # the device link, telemetry, or the tray process.
            self._set_status(t("status.setup_failed", error=f"{type(exc).__name__}: {exc}"))
            return
        if "telemetry: enabled" in results:
            self.set_telemetry_enabled(True)
        if results:
            self._set_status(results[-1][:120])
        self.hub.controller.reload(force=True)

    def toggle_control(self) -> None:
        self.hub.set_control_allowed(not self.cfg["control"]["allow"])
        self._set_status(t("status.control_on") if self.cfg["control"]["allow"] else t("status.control_off"))
        self._update_tray()                       # the tray tick and the Settings box show the same flag
        if self._settings is not None:
            try:
                self._settings.refresh()
            except Exception:
                pass

    def set_control_enabled(self, enabled: bool) -> None:
        if bool(enabled) != bool(self.cfg["control"]["allow"]):
            self.toggle_control()

    def show_command_log(self) -> None:
        win = tk.Toplevel(self.root, bg=BG, padx=14, pady=12)
        win.title(t("log.title"))
        c = self.hub.controller
        head = t("log.control_on") if c.allowed else t("log.control_off")
        tk.Label(win, text=head, bg=BG, fg=FG, font=(FONT, 11, "bold")).pack(anchor="w")
        tk.Label(win, text=t("log.bindings", source=c.path or t("log.bindings_default")),
                 bg=BG, fg=DIM, font=(FONT, 9)).pack(anchor="w", pady=(0, 6))
        box = tk.Text(win, width=78, height=18, bg="#1d2024", fg=FG,
                      font=("Consolas" if sys.platform == "win32" else "Menlo", 10), relief="flat")
        box.pack(fill="both", expand=True)

        def fill():
            if not win.winfo_exists():
                return
            box.configure(state="normal")
            box.delete("1.0", "end")
            sent, refused = t("log.sent"), t("log.refused")
            w = max(len(sent), len(refused))
            for e in list(c.log)[:60]:
                mark = (sent if e["ok"] else refused).ljust(w)
                stamp = time.strftime("%H:%M:%S", time.localtime(e["time"]))
                action = t(f"action.{e['action']}") if e["action"] in self.hub.controller.table else t("log.unknown_action")
                reason = e["reason"]
                if reason == "OK":
                    detail = t("settings.control.game")
                elif reason in {"RATE_LIMITED", "FILTERED", "MAP_INACTIVE", "HOLD_NOT_ALLOWED",
                                "UNKNOWN_ACTION", "FAILED", "UNAUTHENTICATED"}:
                    detail = reason
                elif e["ok"]:
                    detail = t("log.pressed", binding=reason.removeprefix("pressed "))
                elif reason.startswith("binding not supported ("):
                    detail = t("log.unsupported", binding=reason[len("binding not supported ("):-1])
                else:
                    reasons = {"control from iPad is off on the PC": "disabled", "not an allowed action": "denied",
                               "no key bound": "unbound", "busy: previous press still running (dropped)": "busy",
                               "too fast: dropped (one command per 150 ms)": "fast",
                               "Star Citizen is not the active window": "foreground",
                               "bound to the mouse in your profile: not pressed": "mouse"}
                    detail = t(f"log.reason.{reasons.get(reason, 'mode')}")
                box.insert("end", f"{stamp}  {mark}  {action:<22} {detail}\n")
            box.configure(state="disabled")
            win.after(1000, fill)
        fill()
        win.bind("<Escape>", lambda e: win.destroy())

    def toggle_overlay(self) -> None:
        if self._overlay_adjusting:
            self._finish_overlay_adjustment()
        self.cfg["overlay"]["show"] = not bool(self.cfg["overlay"]["show"])
        self.cfg.save()
        if sys.platform != "win32":
            if self.cfg["overlay"]["show"]:
                self.root.deiconify()
                self.root.attributes("-topmost", True)
            else:
                self.root.attributes("-topmost", False)
                self.root.withdraw()
        self._update_tray()

    def set_overlay_enabled(self, enabled: bool) -> None:
        if bool(enabled) != bool(self.cfg["overlay"]["show"]):
            self.toggle_overlay()

    def configure_overlay_position(self) -> None:
        """Tray mode: temporarily accept mouse input, save on release, then become click-through again."""
        if not self._overlay_policy:
            return
        if self._overlay_adjusting:
            self._finish_overlay_adjustment()
            return
        self._overlay_adjusting = True
        self._overlay_policy.set_interactive(True)
        self.lbl_adjust.configure(text=t("overlay.adjusting"))
        self.lbl_adjust.pack(fill="x", pady=(6, 0))
        self.root.configure(cursor="fleur")
        self.root.deiconify()
        self._overlay_policy.api.set_topmost(self._overlay_policy.hwnd)
        self._update_tray()

    def set_overlay_alpha(self, percent: int) -> None:
        self.cfg["overlay"]["alpha"] = overlay_window.alpha_from_transparency(percent)
        self.cfg.save()
        try:
            self.root.attributes("-alpha", self.cfg["overlay"]["alpha"])
            if self._overlay_policy:
                self._overlay_policy.apply(self.cfg["overlay"]["alpha"], self._overlay_adjusting)
        except Exception as e:
            self._overlay_warning = f"overlay opacity failed: {type(e).__name__}: {e}"
        self._update_tray()

    def set_overlay_hold(self, seconds: object) -> None:
        self.cfg["overlay"]["hold_s"] = overlay_window.overlay_hold_s(seconds)
        self.cfg.save()
        self._refresh_overlay()

    def toggle_threat_frame(self) -> None:
        self.cfg["threat_frame"]["enabled"] = not bool(self.cfg["threat_frame"].get("enabled"))
        self.cfg.save()
        if not self.cfg["threat_frame"]["enabled"] and self._threat_frame:
            self._threat_frame.hide()
        self._update_tray()

    def set_threat_enabled(self, enabled: bool) -> None:
        if bool(enabled) != bool(self.cfg["threat_frame"].get("enabled")):
            self.toggle_threat_frame()

    def toggle_threat_flashing(self) -> None:
        self.cfg["threat_frame"]["flashing"] = not bool(self.cfg["threat_frame"].get("flashing", True))
        self.cfg.save()
        self._update_tray()

    def set_threat_flashing(self, enabled: bool) -> None:
        if bool(enabled) != bool(self.cfg["threat_frame"].get("flashing", True)):
            self.toggle_threat_flashing()

    def set_threat_rule(self, signal: str, severity: str, field: str, value: object) -> None:
        if signal not in overlay_window.THREAT_PRIORITY or severity not in ("minor", "major"):
            return
        rule = self.cfg["threat_frame"]["rules"][signal]
        options = {"shape": overlay_window.THREAT_SHAPES, "motion": overlay_window.THREAT_MOTIONS,
                   "color": overlay_window.THREAT_RULE_COLORS, "width": (0, *range(2, 21))}
        if field == "show":
            if not isinstance(value, bool):
                return
        elif field not in options or value not in options[field]:
            return
        if not isinstance(rule.get("levels"), dict):
            rule["levels"] = {}
        if not isinstance(rule["levels"].get(severity), dict):
            rule["levels"][severity] = {}
        rule["levels"][severity][field] = value
        self.cfg.save()

    def _finish_overlay_adjustment(self) -> None:
        if not self._overlay_adjusting:
            return
        self._overlay_adjusting = False
        if self._overlay_policy:
            self._overlay_policy.set_interactive(False)
        self.lbl_adjust.pack_forget()
        self.root.configure(cursor="")
        self._overlay_geometry_key = None
        self.cfg.save()
        self._update_tray()

    def quit(self) -> None:
        self.worker.stop()
        if self.demo_scans:
            self.demo_scans.stop()
        self.hub.shutdown()
        if self._threat_frame:
            self._threat_frame.destroy()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    # ---------------------------------------------------------------- tray
    def _start_tray(self) -> None:
        if sys.platform != "win32":
            return  # pystray and Tk cannot share the main thread on macOS; overlay buttons suffice
        try:
            import pystray
            from PIL import Image
        except ImportError:
            return
        img = tray_icon_image(Image)
        self._pystray = pystray
        self.tray = pystray.Icon("sc-signature", img, self._tray_title(), self._tray_menu())
        self.tray.run_detached()

    def _tray_menu(self):
        """The tray menu in the current language (built again when the language changes)."""
        pystray = self._pystray
        q = self.ui_queue
        M = pystray.MenuItem
        return pystray.Menu(
            M(lambda _i: self._tray_title(), None, enabled=False),
            M(lambda _i: self._tray_tablet_text(), tray_action(q, self.toggle_lan),
              checked=lambda _i: self.tablet_link_enabled()),
            # Owner 25.11: the tablet says "PC: tray icon -> Allow control from the tablet"; this is that one tap.
            # The same flag as Settings -> Controls (hub.set_control_allowed: saved, sent to the tablet at once).
            M(lambda _i: t("tray.control"), tray_action(q, self.toggle_control),
              checked=lambda _i: bool(self.cfg["control"]["allow"])),
            # 30.11: game channel (LIVE/PTU) after control, so the owner's "one tap" control keeps its place
            M(lambda _i: t("tray.channel", channel=self._channel_text()), self._tray_channel_menu()),
            M(lambda _i: t("tray.overlay_state",
                           status=t("state.on") if self.cfg["overlay"]["show"] else t("state.off")),
              tray_action(q, self.toggle_overlay), checked=lambda _i: bool(self.cfg["overlay"]["show"])),
            M(lambda _i: t("tray.threat_state",
                           status=t("state.on") if self.cfg["threat_frame"].get("enabled") else t("state.off")),
              tray_action(q, self.toggle_threat_frame),
              checked=lambda i: bool(self.cfg["threat_frame"].get("enabled")),
              enabled=True),
            M(t("tray.settings"), tray_action(q, self.show_settings)),
            M(lambda _i: t("bp.title"), tray_action(q, self.show_blueprints)),
            M(lambda _i: t("lib.open_reference"), tray_action(q, self.open_reference)),
            M(t("tray.export"), tray_action(q, self.save_diagnostics)),
            M(t("tray.quit"), tray_action(q, self.quit)),
        )

    def _channel_text(self) -> str:
        channel = self.hub.active_channel
        name = channel.get("channel") or t("tray.channel_auto")
        return " ".join(part for part in (name, channel.get("version")) if part)

    def _tray_channel_menu(self):
        """Discovered game channels; choosing one changes a setting, never sends a game command."""
        pystray = self._pystray
        q = self.ui_queue
        M = pystray.MenuItem
        options = self.hub.channels_message().get("available", [])
        selected = self.cfg.get("game", {}).get("channel", "Auto")

        def label(option):
            channel = option.get("channel", "")
            name = t("tray.channel_auto") if channel == "auto" else channel
            return " ".join(part for part in (name, option.get("version")) if part)

        return pystray.Menu(*[
            M(label(option), tray_action(q, lambda channel=option["channel"]: self.set_game_channel(channel)),
              checked=lambda _i, channel=option["channel"]: ("Auto" if channel == "auto" else channel) == selected)
            for option in options
        ])

    def _tray_title(self) -> str:
        channel = self.hub.active_channel
        suffix = " ".join(x for x in (channel.get("channel"), channel.get("version")) if x)
        return f"SC Signature {__version__}" + (f" · {suffix}" if suffix else "")

    def set_game_channel(self, channel: str) -> None:
        self.hub.set_channel(channel)
        if self._blueprints and self._blueprints.exists():
            self._blueprints._render()
        self._update_tray()

    def set_language(self, setting: str) -> None:
        """Tray -> Language: switch at once (menu rebuilt, overlay texts refreshed)."""
        self.cfg["language"] = setting if setting in i18n.available_languages() else "en"
        self.cfg.save()
        i18n.set_language(self.cfg["language"])
        reopen_settings = bool(self._settings and self._settings.exists())
        if reopen_settings:
            self._settings.close()
        if self.tray:
            menu = self._tray_menu()
            try:
                self.tray.menu = menu          # pystray: the setter rebuilds the native menu
            except Exception:
                try:
                    self.tray._menu = menu
                    self.tray.update_menu()
                except Exception:
                    pass
        self._refresh()
        if reopen_settings:
            self.root.after_idle(lambda: self.show_settings("about"))

    def cycle_mode_to(self, mode: str) -> None:
        self.cfg["mode"] = mode
        self.cfg.save()
        if self.hub.scan:
            self.hub.reclassify_scan(self.worker.evaluate(self.hub.scan["value"]))
        self._refresh()

    def _update_tray(self) -> None:
        if self.tray:
            scan = self.hub.scan
            # The version is in the tooltip so a stale copy is recognised at a glance.
            name = f"SC Signature {__version__}"
            self.tray.title = (name + " — " + scan["headline"]) if scan else name
            try:
                self.tray.update_menu()
            except Exception:
                pass

    # ------------------------------------------------------------------ run
    def _reader(self) -> Reader:
        return make_reader(self.ocr_backend, self.cfg["tesseract_cmd"],
                           plausibility(self.table, int(self.cfg["max_count"])), mode=self.cfg["reader"])

    # --------------------------------------------------------- diagnostics
    def _diagnostics_info(self) -> Dict[str, Any]:
        """What goes into diagnostics.txt (scrubbed again by diagnostics.build_report)."""
        from . import diagnostics
        info: Dict[str, Any] = {
            "version": __version__,
            "python": sys.version.split()[0],
            "os": diagnostics.os_text(),
            "ocr backend": self.ocr_backend + (f" ({self.ocr_engine})" if self.ocr_engine else ""),
        }
        info["config save"] = getattr(self.cfg, "last_save_error", None) or "ok"
        try:
            g = capture.game_rect()
            info["game window"] = f"{g['width']}x{g['height']}" if g else "not found"
        except Exception as e:
            info["game window"] = f"error: {type(e).__name__}"
        try:
            info["area"] = capture.area_status()
        except Exception as e:
            info["area"] = f"error: {type(e).__name__}"
        telemetry_cfg = self.cfg.get("telemetry", DEFAULTS["telemetry"])
        info["telemetry configured"] = "on" if telemetry_cfg.get("enabled") else "off"
        info["telemetry reader"] = "on" if self.hub.telemetry_on else "off"
        try:
            info["telemetry status"] = self.hub.telemetry.status
            from .telemetry import game_listen_ports
            ports = game_listen_ports()
            info["StarCitizen local listen ports"] = ", ".join(map(str, ports)) if ports else "none"
        except Exception:
            pass
        srv = self.hub.server
        info["lan server"] = "on" if srv else "off"
        stats = None
        addresses = []
        if srv is not None:
            try:
                info["lan clients"] = self.hub.client_count
                info["lan addresses"] = srv.address_text
                addresses = srv.addresses
                info["bonjour/mdns"] = srv.bonjour_status
                stats = srv.connection_stats()
                info["incoming tcp total / last 60s"] = f"{stats['tcp_total']} / {stats['tcp_last_60s']}"
                info["incoming successful"] = stats["successful"]
                refused = stats["refused"]
                info["incoming refused by code"] = ", ".join(f"{k}={v}" for k, v in refused.items()) or "none"
            except Exception:
                pass
        else:
            info["bonjour/mdns"] = "server off"
        reverse = self.hub.reverse
        info["pc-to-device connector"] = "on" if reverse else "off"
        if reverse is not None:
            info["pc-to-device clients"] = reverse.client_count
            info["direct discovery sockets"] = reverse.discovery_socket_count
            info["pending outbound connections"] = reverse.pending_connection_count
            info["pc-to-device error"] = reverse.error or "none"
        firewall = diagnostics.firewall_rule_status()
        info["windows network profiles"] = diagnostics.windows_network_profiles(addresses)
        info["firewall rule"] = diagnostics.firewall_rule_text(firewall)
        info["line-reader model"] = diagnostics.line_model_present()
        info["language"] = f"{self.cfg.get('language', 'en')} -> {i18n.current()}"
        info["mode"] = self.cfg.get("mode", DEFAULTS["mode"])
        configured_overlay = self.cfg.get("overlay")
        overlay = configured_overlay if isinstance(configured_overlay, dict) else {}
        overlay_defaults = DEFAULTS["overlay"]
        info["overlay"] = "on" if overlay.get("show", overlay_defaults["show"]) else "off"
        alpha = overlay.get("alpha", overlay_defaults["alpha"])
        info["overlay alpha"] = f"{round(overlay_window.clamp_alpha(alpha) * 100)}%"
        info["overlay hotkey"] = overlay.get("hotkey", overlay_defaults["hotkey"])
        info["overlay position"] = (f"{overlay.get('anchor', overlay_defaults['anchor'])} + "
                                    f"{overlay.get('x_pct', overlay_defaults['x_pct'])},"
                                    f"{overlay.get('y_pct', overlay_defaults['y_pct'])}")
        if sys.platform != "win32":
            info["overlay native"] = "disabled (Windows only)"
        elif self._overlay_policy and self._overlay_policy.affinity_ok:
            info["overlay capture exclusion"] = "WDA_EXCLUDEFROMCAPTURE active"
        else:
            info["overlay capture exclusion"] = "WARNING: " + (self._overlay_warning or "not active")
        threat_cfg = self.cfg.get("threat_frame", DEFAULTS["threat_frame"])
        info["threat frame configured"] = "on" if threat_cfg.get("enabled") else "off"
        for key, value in getattr(self, "_threat_debug", {}).items():
            info[f"threat frame {key}"] = value
        info["demo"] = self.demo
        return info

    def save_diagnostics(self) -> None:
        """Show exactly what the local archive will contain before asking where to save it."""
        if self._diagnostics_busy:
            return
        from .scanner import failure_frame_usage
        count, _size = failure_frame_usage()
        win = tk.Toplevel(self.root, bg=BG, padx=20, pady=18)
        win.title(t("diag.preview_title"))
        win.transient(self.root)
        win.attributes("-topmost", False)
        win.bind("<Escape>", lambda _e: win.destroy())
        tk.Label(win, text=t("diag.preview_heading"), bg=BG, fg=FG,
                 font=(self.font_name, 14, "bold"), anchor="w").pack(fill="x")
        items = diagnostics_archive_items(self.help_improve_enabled(), count)
        tk.Label(win, text="\n".join(f"• {item}" for item in items), bg=BG, fg=FG,
                 justify="left", anchor="w", font=(self.font_name, 10)).pack(fill="x", pady=(12, 10))
        tk.Label(win, text=t("diag.preview.warning"), bg=BG, fg=CAUTION, justify="left",
                 wraplength=560, anchor="w", font=(self.font_name, 10, "bold")).pack(fill="x")
        tk.Label(win, text=t("diag.preview.nothing_sent"), bg=BG, fg=DIM, justify="left",
                 wraplength=560, anchor="w", font=(self.font_name, 9)).pack(fill="x", pady=(6, 14))
        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x")
        ttk.Button(buttons, style="Settings.TButton", text=t("diag.preview.cancel"),
                   command=win.destroy).pack(side="right")

        def proceed() -> None:
            win.destroy()
            self._export_diagnostics()

        ttk.Button(buttons, style="Settings.TButton", text=t("diag.preview.continue"),
                   command=proceed).pack(side="right", padx=(0, 8))

    def _export_diagnostics(self) -> None:
        """After the preview: create one scrubbed ZIP locally. Nothing is transmitted."""
        from . import diagnostics, journal
        name = time.strftime("sc-signature-diagnostics-%Y%m%d-%H%M%S.zip")
        target = None
        if sys.platform == "win32":
            try:
                from tkinter import filedialog
                target = filedialog.asksaveasfilename(
                    parent=self.root, title=t("diag.dialog_title"), initialfile=name, defaultextension=".zip",
                    filetypes=[(t("diag.file_type"), "*.zip")])
            except Exception:
                target = None
            else:
                if not target:
                    return            # the owner cancelled the dialog
        if not target:
            target = str(app_dir() / "diagnostics" / name)
        if self._diagnostics_busy:
            return
        self._diagnostics_busy = True
        self._set_status(t("status.diag_saving"))

        def work() -> None:
            # netsh and PowerShell can take seconds: never on the Tk thread, which also carries the overlay,
            # the threat frame and the scan results for the tablet.
            try:
                srv = self.hub.server
                private = [self.cfg["lan"].get("pin"), getattr(srv, "name", None)]
                report = diagnostics.build_report(self._diagnostics_info(), diagnostics.tail(journal.path()),
                                                  private=private,
                                                  link_log_lines=diagnostics.tail(data_dir() / "logs" / "link.log"))
                from .scanner import failure_frame_paths
                frames = failure_frame_paths() if self.help_improve_enabled() else []
                path, error = diagnostics.write_zip(target, report, frames), None
            except Exception as e:
                path, error = None, e
            self.ui_queue.put(lambda: self._diagnostics_saved(path, error))

        threading.Thread(target=work, name="diagnostics", daemon=True).start()

    def _diagnostics_saved(self, path, error) -> None:
        from tkinter import messagebox
        self._diagnostics_busy = False
        if error is not None:
            messagebox.showerror(t("diag.failed_title"), t("diag.failed", error=error), parent=self.root)
            return
        self._set_status(t("status.diag_saved", path=path))
        messagebox.showinfo(t("diag.saved_title"), t("diag.saved", path=path), parent=self.root)

    def help_improve_enabled(self) -> bool:
        return bool((self.cfg.get("diagnostics") or {}).get("help_improve", False))

    def failure_frames_enabled(self) -> bool:
        return self.help_improve_enabled()

    def toggle_help_improve(self) -> None:
        self.set_help_improve_enabled(not self.help_improve_enabled())

    def set_help_improve_enabled(self, enabled: bool) -> None:
        from . import diagnostics as diagnostics_module, journal
        if not enabled and self.help_improve_enabled():
            from tkinter import messagebox
            if not messagebox.askyesno(t("diag.disable_title"), t("diag.disable_confirm"), parent=self.root):
                if getattr(self, "_settings", None):
                    self._settings.refresh()
                return
        settings = self.cfg.get("diagnostics") or {}
        settings["help_improve"] = bool(enabled)
        self.cfg["diagnostics"] = settings
        self.cfg.save()
        journal.enabled = bool(enabled)
        from . import cmdlog
        cmdlog.enabled = bool(enabled)
        self.worker.save_failures = bool(enabled)
        if not enabled:
            diagnostics_module.clear_collected_data((data_dir(), app_dir()))
        if getattr(self, "_settings", None):
            self._settings.refresh()
        self._update_tray()

    def set_failure_frames_enabled(self, enabled: bool) -> None:
        """Compatibility for callers from older settings code."""
        self.set_help_improve_enabled(enabled)

    def failure_frames_status(self) -> str:
        from .scanner import failure_frame_usage
        count, size = failure_frame_usage()
        if size >= 1024 * 1024:
            shown = f"{size / (1024 * 1024):.1f} MB"
        else:
            shown = f"{size / 1024:.0f} KB"
        return t("settings.diagnostics.usage", count=count, size=shown)

    def clear_failure_frames(self) -> None:
        from .scanner import clear_failure_frames
        clear_failure_frames()

    def run(self, select: bool = False, pair: bool = False, settings: Optional[str] = None,
            export_preview: bool = False, blueprints: bool = False) -> None:
        self._start_tray()
        if self.demo:
            self.demo_scans = DemoScans(self.worker.evaluate, self._from_thread(self.hub.on_scan))
            self.demo_scans.start()
            self.status = t("status.demo")
        else:
            self.worker.start()
            if select:
                self.root.after(400, self.select_area)
            else:
                self.status = t("status.first_area")
        if self.cfg["lan"].get("link_enabled", True):
            err = self.hub.start_lan()          # the listener and the fallback connector, always together
            if err:
                self.status = t("status.lan_error", error=err)
        if self.cfg["telemetry"]["enabled"] or self.demo:
            self.hub.start_telemetry(demo=self.demo)
        # Tray mode: no window over the game. Without a tray (e.g. on a Mac) the window is the only UI.
        if sys.platform == "win32" or (not self.cfg["overlay"]["show"] and self.tray):
            self.root.withdraw()
        self._refresh()
        self.root.after(100, self._drain)
        if self._overlay_policy or self._threat_frame:
            self.root.after(0, self._overlay_tick)
        if pairing_needed(pair, bool(self.cfg["lan"].get("link_enabled", True)), self.hub.devices.all()):
            self.root.after(150, self.show_pairing)
        if settings:
            self.root.after(150, lambda: self.show_settings(settings))
        if blueprints:
            self.root.after(150, self.show_blueprints)
        if export_preview:
            self.root.after(200, self.save_diagnostics)
        self.root.mainloop()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sc-signature", description="Star Citizen scanner signature helper")
    ap.add_argument("--select", action="store_true", help="pick the screen area again")
    ap.add_argument("--demo", action="store_true", help="example scans + synthetic telemetry, no screen capture")
    ap.add_argument("--lan", action="store_true", help="turn the iPad/LAN server on for this run")
    ap.add_argument("--pair", action="store_true", help="open the device pairing window after launch")
    ap.add_argument("--settings", nargs="?", const="tablet",
                    choices=("tablet", "game", "overlay", "threat", "control", "diagnostics", "about"),
                    help="open Settings after launch, optionally at a named tab")
    ap.add_argument("--export-preview", action="store_true", help="open the diagnostics archive preview after launch")
    ap.add_argument("--blueprints", action="store_true", help="open the BLUEPRINTS main tab after launch")
    ap.add_argument("--port", type=int, help="LAN port for this run")
    ap.add_argument("--bind", help="LAN address to bind for this run (default: this PC's LAN address)")
    ap.add_argument("--telemetry", action="store_true", help="read the game's telemetry stream for this run")
    ap.add_argument("--threat-frame-demo", choices=["none", "minor", "major", "prox", "misl", "shld", "hit"],
                    help="force one threat-frame review state over the foreground game window")
    ap.add_argument("--ocr", choices=["auto", "windows", "tesseract", "macos"], help="OCR engine")
    ap.add_argument("--lang", choices=i18n.available_languages(), help="interface language for this run")
    ap.add_argument("--config", help="path to config.json")
    ap.add_argument("--read", metavar="IMAGE", help="OCR one image file, print the result and exit")
    ap.add_argument("--mode", choices=["chips", "plain"], help="with --read: chips (find the scan chip) or plain")
    raw = list(sys.argv[1:] if argv is None else argv)
    from . import gamesetup
    if gamesetup.is_setup_call(raw):        # the installer's setup / uninstall steps: no tray, no capture
        capture.enable_dpi_awareness()
        return gamesetup.main(raw)
    args = ap.parse_args(argv)

    capture.enable_dpi_awareness()
    cfg = Config(args.config)
    if args.read:
        from PIL import Image
        from .scanner import ScanWorker
        table = load_table(signatures_path())
        reader = make_reader(args.ocr or cfg["ocr_backend"], cfg["tesseract_cmd"],
                             plausibility(table, int(cfg["max_count"])), mode=args.mode or cfg["reader"])
        value = reader.read(Image.open(args.read))
        print(f"OCR [{reader.engine_name}]: {reader.last_text}")
        for c in getattr(reader, "last_chips", []):
            print(f"  chip {c.icon:>3s} ({c.icon_distance:.2f}): {c.value}")
        print(f"  -> {value} ({reader.last_info.get('how')}, votes {reader.last_info.get('votes')})")
        if value is not None:
            w = ScanWorker(cfg, load_table(signatures_path()), lambda: reader, lambda p: None)
            p = w.evaluate(value)
            print(p["headline"])
            for c in p["candidates"]:
                print("  ", c["name"], "x", c["count"], "—", c["detail"])
        return 0
    if args.lan:
        cfg["lan"]["link_enabled"] = True
    if args.port:
        cfg["lan"]["port"] = args.port
    if args.bind:
        cfg["lan"]["bind"] = args.bind
    if args.telemetry:
        cfg["telemetry"]["enabled"] = True
    from . import journal
    from .netguard import remove_stale_autostart, single_instance
    journal.enabled = bool((cfg.get("diagnostics") or {}).get("help_improve", False))
    from . import cmdlog
    cmdlog.enabled = journal.enabled         # the command log is diagnostics too: opt-in with "Help improve"
    if not single_instance():
        return 0                             # already running: the tray icon is there
    remove_stale_autostart()
    App(cfg, demo=args.demo, ocr_backend=args.ocr, threat_demo=args.threat_frame_demo,
        language_override=args.lang).run(
        select=args.select, pair=args.pair, settings=args.settings, export_preview=args.export_preview,
        blueprints=args.blueprints)
    return 0
