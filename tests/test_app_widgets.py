"""Every widget attribute the window refreshes must be created first (0.2.0/0.2.1 crashed at start:
'App' object has no attribute 'btn_pair' — the button was made but never kept)."""
import re
import ast
import queue
import tkinter as tk
from pathlib import Path

from sc_signature.app import App, diagnostics_archive_items, pairing_needed, tray_action

APP = Path(__file__).resolve().parents[1] / "sc_signature" / "app.py"
SETTINGS = APP.with_name("settingsui.py")


def _literal(path, name):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == name for target in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path.name}")


def test_every_used_widget_is_assigned():
    src = APP.read_text(encoding="utf-8")
    used = set(re.findall(r"self\.((?:btn|lbl)_\w+)\.", src))
    assigned = set(re.findall(r"self\.((?:btn|lbl)_\w+)\s*=", src))
    assert used <= assigned, f"used but never created: {sorted(used - assigned)}"


def test_tray_has_settings_help_improve_and_export():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    tray_method = next(node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                       and node.name == "_tray_menu")
    menu = next(node.value for node in ast.walk(tray_method) if isinstance(node, ast.Return))
    assert isinstance(menu, ast.Call) and isinstance(menu.func, ast.Attribute) and menu.func.attr == "Menu"
    tray_item_keys = _literal(APP, "TRAY_ITEM_KEYS")
    assert len(tray_item_keys) == len(set(tray_item_keys)) == 10
    # owner 25.11: "control from the tablet" is one tap in the tray, as every hint says
    assert tray_item_keys == ("tablet_link", "control", "channel", "overlay", "threat", "settings", "blueprints", "reference", "export",
                              "quit")
    # The disabled title precedes ten actionable entries.
    assert len(menu.args) == 11


def test_tray_action_accepts_native_callback_arguments_and_queues_tk_work():
    q = queue.Queue()
    callback = lambda: None
    tray_action(q, callback)(object(), object())
    assert q.get_nowait() is callback


def test_pairing_window_opens_automatically_only_when_link_is_on_and_no_trust_remains():
    assert pairing_needed(False, True, [])
    assert not pairing_needed(False, True, [{"id": "remembered"}])
    assert not pairing_needed(False, False, [])
    assert pairing_needed(True, False, [{"id": "remembered"}])


def test_export_preview_matches_opt_in_state():
    off = diagnostics_archive_items(False, 12)
    on = diagnostics_archive_items(True, 12)
    assert len(off) == 2 and "no journals or screenshots" in off[-1]
    assert len(on) == 3 and "journals" in on[1] and "12" in on[2]


def test_settings_recreates_a_window_that_dies_while_being_focused(monkeypatch):
    class Stale:
        def exists(self):
            return True
        def focus(self, _tab):
            raise tk.TclError("window was deleted")

    created = []
    class Replacement:
        def __init__(self, app, tab):
            created.append((app, tab))

    import sc_signature.settingsui as settingsui
    monkeypatch.setattr(settingsui, "SettingsWindow", Replacement)
    app = type("FakeApp", (), {"_settings": Stale()})()
    App.show_settings(app, "game")
    assert created == [(app, "game")]
    assert isinstance(app._settings, Replacement)


def test_setup_failure_does_not_escape_into_the_main_tk_loop(monkeypatch):
    import sc_signature.gamesetup as gamesetup
    import sc_signature.setupui as setupui
    monkeypatch.setattr(gamesetup, "state_path", lambda: Path("unused"))
    monkeypatch.setattr(gamesetup, "SetupState", lambda _path: object())
    monkeypatch.setattr(setupui, "run_setup_window", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("uac")))
    seen = []
    app = type("FakeApp", (), {
        "root": object(),
        "cfg": None,
        "hub": type("Hub", (), {"controller": type("Controller", (), {"reload": lambda *a, **k: None})()})(),
        "_set_status": lambda _self, text: seen.append(text),
    })()
    App.show_setup(app)
    assert seen and "RuntimeError" in seen[0]


def test_every_requested_setting_is_reachable_in_settings():
    tab_keys = _literal(SETTINGS, "TAB_KEYS")
    settings_by_tab = _literal(SETTINGS, "SETTINGS_BY_TAB")
    assert tab_keys == ("tablet", "game", "overlay", "threat", "control", "diagnostics", "about")
    assert set(settings_by_tab) == set(tab_keys)
    reachable = {setting for settings in settings_by_tab.values() for setting in settings}
    assert {
        "ui_style", "help_improve", "export_diagnostics", "concept",
        "tablet_link", "paired_devices", "pairing_code",
        "overlay_enabled", "overlay_opacity", "overlay_position", "overlay_hold",
        "threat_enabled", "threat_levels", "threat_flashing",
        "game_folder", "telemetry", "game_channel", "screen_area", "recognition_mode", "mode_keys", "hold_on_zoom",
        "tablet_control", "key_bindings", "language", "diagnostic_usage", "about",
    } <= reachable


def test_settings_window_is_not_always_on_top():
    src = SETTINGS.read_text(encoding="utf-8")
    assert 'self.win.attributes("-topmost", False)' in src
    assert 'self.win.attributes("-topmost", True)' not in src
    assert 'root.attributes("-topmost", True)' not in APP.with_name("setupui.py").read_text(encoding="utf-8")


def test_old_plaque_button_row_was_replaced_by_one_settings_gear():
    src = APP.read_text(encoding="utf-8")
    build = src[src.index("    def _build(self)"):src.index("    def _init_overlay_window")]
    assert "self.btn_settings" in build
    for old in ("btn_area", "btn_mode", "btn_lan", "btn_tel", "btn_pair", "btn_firewall"):
        assert f"self.{old}" not in build


def test_text_refresh_does_not_recalculate_the_fixed_overlay_position():
    src = APP.read_text(encoding="utf-8")
    refresh = src[src.index("    def _refresh_overlay"):src.index("    def _refresh(self)")]
    tick = src[src.index("    def _overlay_tick"):src.index("    def _threat_frame_tick")]
    assert "_overlay_geometry_key" not in refresh
    assert "size = self._overlay_fixed" in tick
    assert "safe_position" in tick


def test_settings_lifecycle_and_concept_are_local(tmp_path):
    from unittest.mock import Mock
    from tkinter import ttk
    import pytest
    from sc_signature.config import Config
    from sc_signature.settingsui import TAB_KEYS
    from sc_signature import i18n
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Native Tk needs a window system: {exc}")
    root.withdraw()
    app = Mock()
    app.root, app.cfg, app.font_name = root, Config(tmp_path / "config.json"), "Arial"
    app.hub.telemetry_on = False
    app.hub.telemetry.status = "off"
    app.hub.active_channel = {"channel": "LIVE", "version": "4.10"}
    app.hub.channels_message.return_value = {"available": [], "active": {}}
    app.hub.devices.all.return_value = []
    app.hub.controller.catalogue.return_value = {"groups": []}
    app.tablet_link_enabled.return_value = False
    app.failure_frames_enabled.return_value = False
    app.help_improve_enabled.return_value = False
    app.tablet_link_status.return_value = ""
    app.failure_frames_status.return_value = ""
    app._settings = None
    try:
        for language in ("en", "ru"):
            i18n.set_language(language)
            App.show_settings(app, "threat")
            view = app._settings
            App.show_settings(app, "game")
            assert app._settings is view and view.selected == "game"
            App.show_settings(app, "threat")
            root.update_idletasks()
            assert view.selected == "threat"
            for width in (720, 980):
                view.win.geometry(f"{width}x700")
                root.update_idletasks()
                canvas = view.canvases["threat"]
                for button in view.nav.values():
                    assert button.winfo_rootx() >= view.win.winfo_rootx()
                    assert button.winfo_width() >= button.winfo_reqwidth()
                    assert button.winfo_rootx() + button.winfo_width() <= canvas.winfo_rootx()
                frontier = list(canvas.winfo_children())
                fields = []
                while frontier:
                    widget = frontier.pop()
                    frontier.extend(widget.winfo_children())
                    if isinstance(widget, ttk.Combobox):
                        fields.append(widget)
                assert len(fields) == 4
                for field in fields:
                    assert field.winfo_width() >= field.winfo_reqwidth()
                    assert field.winfo_rootx() + field.winfo_width() <= canvas.winfo_rootx() + canvas.winfo_width()
            assert not bool(int(view.win.attributes("-topmost")))
            assert all("threat_" + s + "." + level in view.vars
                       for s in ("prox", "misl", "hit", "shld") for level in ("minor", "major"))
            for key in TAB_KEYS:
                view.focus(key)
                assert view.selected == key
            view._concept()
            dialog = next(child for child in view.win.winfo_children() if isinstance(child, tk.Toplevel))
            assert len([w for w in dialog.winfo_children() if isinstance(w, ttk.Button)]) == 1
            assert not bool(int(dialog.attributes("-topmost")))
            dialog.destroy()
            view.close()
            assert app._settings is None
        app.hub.controller.handle.assert_not_called()
        assert not app.cfg.path.exists()
    finally:
        root.destroy()
        i18n.set_language("en")


def test_one_failing_ui_callback_never_stops_the_queue_pump(monkeypatch):
    """Scan results for the tablet travel through this queue: a single exception must not end it."""
    import queue

    import sc_signature.app as app_module
    logged, ran, scheduled = [], [], []
    monkeypatch.setattr(app_module, "_journal", logged.append)
    app = App.__new__(App)
    app.ui_queue = queue.Queue()
    app.root = type("Root", (), {"after": lambda _self, ms, fn: scheduled.append(ms)})()
    app.ui_queue.put(lambda: (_ for _ in ()).throw(RuntimeError("settings could not open")))
    app.ui_queue.put(lambda: ran.append("scan forwarded"))
    App._drain(app)
    assert ran == ["scan forwarded"] and scheduled == [100]
    assert logged and "RuntimeError" in logged[0]


def test_saving_diagnostics_runs_netsh_and_powershell_off_the_tk_thread(monkeypatch, tmp_path):
    import queue
    import threading

    import sc_signature.app as app_module
    threads = []
    monkeypatch.setattr(app_module.sys, "platform", "darwin")
    monkeypatch.setattr(app_module, "app_dir", lambda: tmp_path)
    app = App.__new__(App)
    app.ui_queue, app._diagnostics_busy = queue.Queue(), False
    app._set_status = lambda text: None
    app.hub = type("Hub", (), {"server": None})()
    app.cfg = {"lan": {}, "diagnostics": {"help_improve": False}}
    app._diagnostics_info = lambda: threads.append(threading.current_thread().name) or {"version": "x"}
    app.help_improve_enabled = lambda: False
    App._export_diagnostics(app)
    deadline = __import__("time").time() + 5
    while app.ui_queue.empty() and __import__("time").time() < deadline:
        __import__("time").sleep(0.02)
    assert threads == ["diagnostics"]
    assert not app.ui_queue.empty()          # the result comes back to Tk through the queue


def test_help_improve_is_opt_in_and_confirmed_opt_out_deletes_accumulated_data(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from tkinter import messagebox
    from sc_signature.config import Config

    data = tmp_path / "data"
    monkeypatch.setenv("SCSIG_DATA_DIR", str(data))
    cfg = Config(data / "config.json")
    app = App.__new__(App)
    app.cfg = cfg
    app.worker = SimpleNamespace(save_failures=None)
    app.root = object()
    app._settings = None
    app._update_tray = lambda: None
    assert not App.help_improve_enabled(app)

    App.set_help_improve_enabled(app, True)
    assert App.help_improve_enabled(app) and app.worker.save_failures is True
    log = data / "logs" / "mode.log"
    log.parent.mkdir(parents=True)
    log.write_text("saved", encoding="utf-8")

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: False)
    App.set_help_improve_enabled(app, False)
    assert App.help_improve_enabled(app) and log.exists()

    monkeypatch.setattr(messagebox, "askyesno", lambda *a, **k: True)
    App.set_help_improve_enabled(app, False)
    assert not App.help_improve_enabled(app) and not log.exists() and app.worker.save_failures is False


def test_hub_events_are_coalesced_into_one_refresh_per_quarter_second():
    import queue
    import threading

    app = App.__new__(App)
    app.ui_queue = queue.Queue()
    app._refresh_lock, app._refresh_pending, app._last_refresh = threading.Lock(), False, float("-inf")
    delays, refreshed = [], []
    app.root = type("Root", (), {"after": lambda _self, ms, fn: (delays.append(ms), fn())})()
    app._refresh = lambda: refreshed.append(True)
    for _ in range(50):                      # a burst of HUD / scan events from other threads
        App._request_refresh(app)
    assert app.ui_queue.qsize() == 1
    app.ui_queue.get_nowait()()
    assert refreshed == [True] and delays == [0]
    App._request_refresh(app)
    app.ui_queue.get_nowait()()
    assert len(refreshed) == 2 and 200 <= delays[-1] <= 250   # the next one waits out the quarter second


def _texts(widget):
    out = []
    for child in widget.winfo_children():
        try:
            out.append(str(child.cget("text")))
        except tk.TclError:
            pass
        out.extend(_texts(child))
    return out


def test_pairing_window_shows_code_and_address_renews_the_code_and_names_the_connected_device(tmp_path):
    """Owner 25.11: the PC window shows the code and, large, the PC's address; no fingerprint, no
    "expired"; the code renews by itself; "Connected: <device>" only once that device got its data."""
    import time as time_module
    from types import SimpleNamespace
    import pytest
    from sc_signature import i18n, pairing

    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Native Tk needs a window system: {exc}")
    root.withdraw()
    now = [1000.0]
    window = pairing.PairingWindow(clock=lambda: now[0])
    devices = []
    hub = SimpleNamespace(
        pairing=window, last_connected=None,
        open_pairing=window.open, close_pairing=window.close,
        lan_addresses=lambda: ["192.168.1.20:8765"],
        devices=SimpleNamespace(all=lambda: list(devices)),
    )
    app = SimpleNamespace(root=root, hub=hub, _pair_win=None, tablet_link_enabled=lambda: True)
    app._window = lambda title: App._window(app, title)
    try:
        for language in ("ru", "en"):
            i18n.set_language(language)
            App.show_pairing(app)
            win = app._pair_win
            root.update()
            first = window.code
            texts = " | ".join(_texts(win))
            assert pairing.show_code(first) in texts and "192.168.1.20:8765" in texts
            low = texts.lower()
            for banned in ("отпечат", "код пк", "pc id", "fingerprint", "expired", "закрыт", "привяз"):
                assert banned not in low, banned
            if language == "ru":
                assert not re.search(r"[A-Za-z]{3,}", texts.replace("192.168.1.20:8765", "")
                                     .replace(pairing.show_code(first), "")), texts

            now[0] += pairing.WINDOW_S + 1                       # two minutes later: a new code by itself
            time_module.sleep(0.6)
            root.update()
            time_module.sleep(0.1)
            root.update()
            assert window.is_open and window.code != first
            assert pairing.show_code(window.code) in " | ".join(_texts(win))

            devices[:] = [{"id": "ab" * 8, "name": "Pixel 9", "paired": round(time_module.time())}]
            hub.last_connected = "ab" * 8
            App._on_device_connected(app)
            done = " | ".join(_texts(win))
            assert i18n.t("pair.done", name="Pixel 9") in done and i18n.t("pair.done_close") in done
            assert win.winfo_exists()                            # the owner closes it himself
            win.destroy()
    finally:
        i18n.set_language("en")
        root.destroy()


def test_tray_control_tick_switches_the_flag_the_tablet_sees_and_settings_follow(tmp_path, monkeypatch):
    """The tray item and Settings -> Controls are one flag: saved, sent to the tablet at once, both show it."""
    import json
    from types import SimpleNamespace
    from sc_signature import i18n
    from sc_signature.config import Config
    from sc_signature.hub import Hub

    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path / "data"))
    cfg = Config(tmp_path / "config.json")
    hub = Hub(cfg)
    sent = []
    monkeypatch.setattr(hub, "_publish", sent.append)
    monkeypatch.setattr(hub, "channels_message", lambda: {
        "type": "channels", "available": [{"channel": "auto"}], "active": {"channel": "", "version": ""},
    })
    refreshed, ticks = [], []
    app = SimpleNamespace(hub=hub, cfg=cfg, _set_status=lambda _s: None, _update_tray=lambda: ticks.append(1),
                          _settings=SimpleNamespace(refresh=lambda: refreshed.append(1)), ui_queue=queue.Queue(),
                          _tray_tablet_text=lambda: "", tablet_link_enabled=lambda: False,
                          toggle_lan=None, toggle_overlay=None, toggle_threat_frame=None, show_settings=None, show_blueprints=None, open_reference=None,
                          save_diagnostics=None, quit=None)
    app._channel_text = lambda: App._channel_text(app)
    app._tray_channel_menu = lambda: App._tray_channel_menu(app)
    app.set_game_channel = lambda channel: App.set_game_channel(app, channel)
    app.toggle_control = lambda: App.toggle_control(app)
    app._pystray = SimpleNamespace(MenuItem=lambda text, action, **kw: SimpleNamespace(text=text, action=action, **kw),
                                   Menu=lambda *items: list(items))
    try:
        i18n.set_language("ru")
        menu = App._tray_menu(app)
        item = menu[2]                              # title, tablet link, then channel submenu
        assert item.text(None) == "Разрешить управление с планшета" and item.checked(None) is False
        assert cfg["control"]["allow"] is False
        item.action()                                  # the tray click: queued for the Tk thread
        app.ui_queue.get_nowait()()
        assert cfg["control"]["allow"] is True and item.checked(None) is True
        assert json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))["control"]["allow"] is True
        assert sent and sent[-1]["type"] == "controls" and sent[-1]["allowed"] is True    # what the tablet gets
        assert refreshed and ticks                     # the Settings box and the tray tick follow
        App.set_control_enabled(app, False)            # and from Settings back: the tray tick follows too
        assert item.checked(None) is False and sent[-1]["allowed"] is False
    finally:
        i18n.set_language("en")
        hub.shutdown()
