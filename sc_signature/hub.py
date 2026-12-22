"""Glue: latest scan + history + telemetry -> overlay and LAN clients."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import pairing
from .lanserver import LanServer, announce_signature, bind_allowed
from .reverse import ReverseConnector
from .scanner import ScanHistory
from .gamelog import Contracts, GameLog
from .telemetry import DemoSource, GrpcSource, TelemetryState

# 5.0 `ActorOperatorMode` is authoritative when present.  The values below are
# deliberately a table, rather than inferred from HUD pixels: SCANNING merely
# says when the scanner should inspect the screen (scan values are not telemetry).
#
# | operator mode | tablet tab |
# | SCANNING | scanner |
# | FLIGHT, COMBAT, QUANTUM_NAVIGATION, TURRET, MISSILE, MINING, SALVAGE, REFUEL | ship |
# | INACTIVE without a vehicle | body |
# | UNSPECIFIED/absent and every other mode | 4.10 context fallback |
OPERATOR_TAB = {
    "SCANNING": "scanner", "FLIGHT": "ship", "COMBAT": "ship",
    "MINING": "ship", "SALVAGE": "ship", "REFUEL": "ship",
    "QUANTUM_NAVIGATION": "ship", "TURRET": "ship", "MISSILE": "ship",
}


class Hub:
    def __init__(self, cfg, web_dir: Optional[Path] = None) -> None:
        self.cfg = cfg
        self.web_dir = web_dir           # unused since protocol v2 (no web page: devices use the apps over TLS)
        self.devices = pairing.DeviceStore(cfg)
        self.pairing = pairing.PairingWindow()
        self.lan_error: Optional[str] = None
        self.scan: Optional[Dict[str, Any]] = None
        self.history = ScanHistory(10)
        self.telemetry = TelemetryState()
        self.active_channel: Dict[str, str] = {"channel": "", "version": ""}
        self._tsource = None
        self.server: Optional[LanServer] = None
        # The fallback transport: the PC connects to a device that could not reach the PC's listener
        # (firewall, "Public" network, VPN). Same pairing code, same token, same messages (reverse.py).
        self.reverse: Optional[ReverseConnector] = None
        self.last_connected: Optional[str] = None     # device id of the latest device that really got data
        self.listeners: List[Callable[[str], None]] = []
        from .control import Controller
        from .sendinput import game_in_foreground, make_sender
        self.controller = Controller(cfg, make_sender(), game_in_foreground,
                                     on_log=lambda e: self._notify("command"))
        self.controller.trigger_game_action = self._trigger_game_action
        self.controller.guard = self._control_guard
        self.controller.operator = self._operator
        self.game_log = GameLog(None)
        self._turret_controls = False
        self._lan_lock = threading.RLock()
        self._announce_signature = announce_signature()
        self._last_network_check = 0.0
        self._pump_stop = threading.Event()
        self._last_mode_key = None
        self.mode_msg: Optional[Dict[str, Any]] = None
        self._vehicle_class: Optional[str] = None
        self._seat: Optional[str] = None
        self._route_lock = threading.RLock()
        threading.Thread(target=self._pump, name="telemetry-pump", daemon=True).start()

    def diagnostic_logging_enabled(self) -> bool:
        return bool((self.cfg.get("diagnostics") or {}).get("help_improve", False))

    @staticmethod
    def tab_for(activity: Optional[str], operator: Optional[str], context: Optional[str]) -> str:
        """Route between public screens; the documented 5.0 table wins over 4.10 inference."""
        if operator in OPERATOR_TAB:
            return OPERATOR_TAB[operator]
        if operator == "INACTIVE" and context not in ("ship", "vehicle", "turret", "seated"):
            return "body"
        if context in ("on_foot", "eva", "dead", "downed"):
            return "body"
        if activity == "scanning":
            return "scanner"
        return "ship"

    def _mode_event(self) -> None:
        snap = self.telemetry.snapshot() if self.telemetry_on else {}
        ctx = snap.get("context")
        operator = (((snap.get("frames") or {}).get("actor") or {}).get("state") or {}).get("operator_mode")
        if operator == "UNSPECIFIED":
            operator = None
        activity = "scanning" if operator == "SCANNING" else None
        turret = operator == "TURRET" and self._operator() == "TURRET"
        if self._turret_controls != turret:
            self._turret_controls = turret
            self.publish_controls()
        with self._route_lock:
            tab = self.tab_for(activity, operator, ctx)
            key = (tab, activity, operator, ctx, self._vehicle_class)
            if key != self._last_mode_key:
                self._announce(tab, activity, operator, ctx)

    def _operator(self):
        snap = self.telemetry.snapshot()
        if snap["status"] == "live" and snap["age"].get("actor", 99) < 2:
            return snap["frames"].get("actor", {}).get("state", {}).get("operator_mode")

    @staticmethod
    def _ship_class(frames):
        import re
        name = frames.get("vehicle", {}).get("state", {}).get("class_name", "")
        return re.sub(r"_\d{6,}$", "", name)

    def _control_guard(self, action: str) -> Optional[str]:
        # Never silently turn a rejected LIVE session into keyboard control.
        return "UNAUTHENTICATED" if self.telemetry.status == "unauthenticated" else None

    def _announce(self, tab: str, activity: Optional[str], operator: Optional[str], ctx: Optional[str]) -> None:
        previous = self._last_mode_key
        # A change of role on the same dashboard is a real edge. Seat metadata is not.
        edge = previous is None or (tab, operator) != (previous[0], previous[2])
        self._last_mode_key = (tab, activity, operator, ctx, self._vehicle_class)
        from . import journal
        journal.write(f"tab {tab} activity={activity} operator={operator} context={ctx} "
                      f"ship={self._vehicle_class} seat={self._seat}")
        self.mode_msg = {"type": "mode", "tab": tab, "activity": activity, "context": ctx,
                         "operator": operator, "ship_class": self._vehicle_class,
                         "route_edge": edge, "time": time.time()}
        self._publish(self.mode_msg)

    def _check_vehicle(self) -> None:
        """A ship or seat change routes to Ship (or On foot) without external role data."""
        st = (self.telemetry.frames.get("vehicle") or {}).get("state") or {}
        cls = st.get("class_name") or None
        seat = ((self.telemetry.frames.get("actor") or {}).get("state") or {}).get("seat_name") or None
        changed = False
        if cls and cls != self._vehicle_class:
            changed = self._vehicle_class is not None
            self._vehicle_class = cls
        if seat and seat != self._seat:
            changed = changed or self._seat is not None
            self._seat = seat
        if changed:
            self.ship_changed()

    def ship_changed(self) -> None:
        from . import journal
        journal.write(f"ship/seat changed -> {self._vehicle_class} / {self._seat}: remembered mode dropped")
        self._mode_event()

    # ------------------------------------------------------------- scans
    REFRESH_S = 1.0

    def signature_seen(self, value: Optional[int] = None) -> None:
        """A current pin refreshes its card; AUTO follows confirmed HUD mode transitions only."""
        now = time.time()
        if value is not None and self.scan and self.scan.get("value") == value:
            # Local overlay expiry follows the last actual read, not the throttled tablet-card timestamp.
            self.scan["seen_time"] = now
            if now - float(self.scan.get("time") or 0) >= self.REFRESH_S:
                self.scan["time"] = now           # the same dict is the top of the history
                self._publish({"type": "scan", **self._scan_msg()})
                self._notify("scan")

    def on_scan(self, payload: Dict[str, Any]) -> None:
        now = time.time()
        payload["seen_time"] = now
        self.scan = payload
        self.history.add(payload)
        self._publish({"type": "scan", **self._scan_msg()})
        self._notify("scan")

    def _scan_msg(self) -> Dict[str, Any]:
        return {"scan": self.scan, "history": self.history.items()}

    def reclassify_scan(self, result: Dict[str, Any]) -> None:
        """Changing a category updates the last card in place without observing another chip."""
        if self.scan and self.scan["value"] == result["value"]:
            self.scan.update({k: v for k, v in result.items() if k != "time"})
            self._publish({"type": "scan", **self._scan_msg()})
            self._notify("scan")

    # --------------------------------------------------------- telemetry
    @property
    def telemetry_on(self) -> bool:
        return self._tsource is not None

    def start_telemetry(self, demo: bool = False) -> None:
        self.stop_telemetry()
        # A cancelled RPC unwinds asynchronously. Its last frame/status belongs to
        # the old session and must never overwrite the new source's live state.
        state = TelemetryState()
        self.telemetry = state
        install = None
        installs = []
        if not demo:
            try:
                installs = self._channel_installs()
                install = self._refresh_active_channel(installs)
                if install:
                    # Read key bindings from the active channel only.  This wins
                    # over generic LIVE discovery but does not write the file.
                    self.cfg["control"]["actionmaps"] = str(install.channel_dir / "user" / "client" / "0" / "Profiles" / "default" / "actionmaps.xml")
                    self.controller.reload(force=True)
            except Exception:
                self.active_channel = {"channel": "", "version": ""}
        self.game_log = GameLog(install.channel_dir if install else None,
                                Contracts.load(install.channel) if install else None)
        if demo:
            self._tsource = DemoSource(state, hz=10)
        else:
            def remember(addr: str) -> None:  # a working game port found automatically
                if self.telemetry is not state or not self.telemetry_on:
                    return
                self.cfg["telemetry"]["address"] = addr
                self.cfg.save()

            def before_connect() -> None:
                nonlocal install
                # Auto may have selected LIVE before a different executable started.
                # Re-evaluate on a new game connection, never on each telemetry frame.
                if self.telemetry is not state or not self.telemetry_on:
                    return
                if self.cfg.get("game", {}).get("channel", "Auto").lower() == "auto":
                    try:
                        from .gamesetup import select_channel
                        current = select_channel(installs, "Auto")
                    except OSError:
                        current = None
                    if current and self.game_log.path != current.channel_dir / "Game.log":
                        log = GameLog(current.channel_dir, Contracts.load(current.channel))
                        if self.telemetry is not state or not self.telemetry_on:
                            return
                        install = current
                        self.game_log = log
                        self.active_channel = {"channel": current.channel, "version": current.version}
                        self.cfg["control"]["actionmaps"] = str(current.channel_dir / "user" / "client" / "0" /
                                                              "Profiles" / "default" / "actionmaps.xml")
                        self.controller.reload(force=True)

            def actions_for_session(actions: Dict[str, bool]) -> None:
                if self.telemetry is state and self.telemetry_on:
                    self._set_game_actions(actions)

            self._tsource = GrpcSource(self.cfg["telemetry"]["address"], state, on_found=remember,
                                       on_actions=actions_for_session, before_connect=before_connect,
                                       passphrase=lambda: self._passphrase_reader(install)())
        self._tsource.start()

    @staticmethod
    def _passphrase_reader(install):
        """5.0: the channel's USER.cfg passphrase, read fresh on every (re)connect. In memory only:
        never logged, never published to devices, never written anywhere by this program."""
        if install is None:
            return lambda: None
        from .gamesetup import read_passphrase
        user_cfg = install.user_cfg
        return lambda: read_passphrase(user_cfg)

    def _set_game_actions(self, actions: Dict[str, bool]) -> None:
        from . import cmdlog
        cmdlog.write("game_actions", count=len(actions), holdable=sum(1 for v in actions.values() if v))
        self.controller.game_actions = dict(actions)
        self.publish_controls()

    def _channel_installs(self):
        """Installed channels, without exposing their personal filesystem paths to devices."""
        from .gamesetup import find_installs
        return find_installs()

    def _refresh_active_channel(self, installs=None):
        from .gamesetup import select_channel
        install = select_channel(self._channel_installs() if installs is None else installs, self.cfg.get("game", {}).get("channel", "Auto"))
        self.active_channel = ({"channel": install.channel, "version": install.version} if install else
                               {"channel": "", "version": ""})
        return install

    def channels_message(self) -> Dict[str, Any]:
        """The safe public channel menu: names and build versions, never install locations."""
        try:
            installs = self._channel_installs()
            available = [{"channel": "auto"}] + [
                {"channel": install.channel, "version": install.version}
                for install in sorted(installs, key=lambda item: item.channel)
            ]
            # A PC may enable the link before telemetry starts, so calculate the active build here too.
            from .gamesetup import select_channel
            install = select_channel(installs, self.cfg.get("game", {}).get("channel", "Auto"))
            active = ({"channel": install.channel, "version": install.version} if install else
                      {"channel": "", "version": ""})
            self.active_channel = active
        except Exception:
            available, active = [{"channel": "auto"}], dict(self.active_channel)
        return {"type": "channels", "available": available, "active": active}

    def set_channel(self, channel: str) -> bool:
        """Apply a paired tablet's settings choice; this is never a game-control action."""
        try:
            installs = self._channel_installs()
            wanted = "Auto" if channel == "auto" else channel
            if wanted != "Auto" and wanted not in {install.channel for install in installs}:
                return False
            self.cfg["game"]["channel"] = wanted
            self.cfg.save()
            self._refresh_active_channel()
            if self.telemetry_on:
                self.start_telemetry()
            self._publish(self.channels_message())
            self._notify("channel")
            return True
        except Exception:
            return False

    def _trigger_game_action(self, action: str, hold_ms: int) -> tuple[bool, str]:
        """One loopback RPC, optional duration only for an advertised hold."""
        from .control import TRANSFORMS, remember_transform, valid_hold
        actions = getattr(getattr(self, "controller", None), "game_actions", {})
        if not valid_hold(action, hold_ms, actions):
            return False, "HOLD_NOT_ALLOWED"
        try:
            import grpc
            from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc
            from .telemetry import auth_metadata
            from . import cmdlog
            source = self._tsource if isinstance(self._tsource, GrpcSource) else None
            if source is None:
                cmdlog.write("trigger", action=action, status="FAILED",
                             detail=f"no gRPC source ({type(self._tsource).__name__})")
                return False, "FAILED"
            channel = grpc.insecure_channel(source.address)
            try:
                ship = self._ship_class(self.telemetry.snapshot()["frames"]) if action in TRANSFORMS else ""
                request = api_pb2.TriggerGameActionRequest(action_name=action)
                if hold_ms:
                    request.hold_ms = hold_ms
                reply = api_pb2_grpc.GameTelemetryServiceStub(channel).TriggerGameAction(
                    request, timeout=2,
                    metadata=auth_metadata(source._secret()))
                field = reply.DESCRIPTOR.fields_by_name["status"]
                status = field.enum_type.values_by_number[reply.status].name.removeprefix("TRIGGER_GAME_ACTION_STATUS_")
                if status == "FAILED" and not reply.message:
                    # the one cause the person can fix: Trigger Actions off in the game's telemetry settings
                    from .gamesetup import trigger_actions_enabled
                    log_path = getattr(self.game_log, "path", None)
                    if log_path is not None and trigger_actions_enabled(Path(log_path).parent) is False:
                        status = "TRIGGER_ACTIONS_OFF"
                cmdlog.write("trigger", action=action, hold_ms=hold_ms, status=status,
                             game_message=reply.message[:300], passphrase_sent=bool(source._secret()))
                if ship:
                    remember_transform(self.cfg, action, status, ship)
                return status == "OK", status
            finally:
                channel.close()
        except Exception as e:
            # a wrong or missing 5.0 passphrase is the one failure the person can fix: say so, not "FAILED"
            code = getattr(e, "code", None)
            try:
                from . import cmdlog
                cmdlog.write("trigger", action=action, status="EXCEPTION", error=type(e).__name__,
                             grpc_code=getattr(code(), "name", "") if callable(code) else "")
            except Exception:
                pass
            if callable(code) and getattr(code(), "name", "") == "UNAUTHENTICATED":
                return False, "UNAUTHENTICATED"
            return False, "FAILED"

    def stop_telemetry(self) -> None:
        if self._tsource:
            source, self._tsource = self._tsource, None
            source.stop()
            self.telemetry.set_status("off")
            self.game_log = GameLog(None)
            if isinstance(source, GrpcSource):
                self._set_game_actions({})

    def _pump(self) -> None:
        last_version = -1
        last_sent = 0.0
        last_beat = 0.0
        clients = -1
        while not self._pump_stop.is_set():
            now0 = time.time()
            if now0 - self._last_network_check >= 2.0:
                self._last_network_check = now0
                signature = announce_signature()
                if signature != self._announce_signature:
                    self._announce_signature = signature
                    self._lan_addresses_changed()
            links = [link for link in (self.server, self.reverse) if link is not None]
            if links:
                # heartbeat: lets the iPad tell "PC alive, nothing new" from "PC stopped sending"
                if now0 - last_beat >= 2.0:
                    self._publish({"type": "status", "time": now0, "telemetry": self.telemetry.status})
                    last_beat = now0
                    if self.controller.reload():   # actionmaps.xml changed (stat only)
                        self._publish(self.controller.catalogue())
                count = sum(link.client_count for link in links)
                if count != clients:
                    clients = count
                    self._notify("clients")
            if self.telemetry_on:
                self.game_log.poll()
            self._check_vehicle()
            if self.telemetry_on or self.mode_msg is not None:
                self._mode_event()      # expire screen evidence even without a telemetry source
            hz = max(1.0, float(self.cfg["telemetry"].get("publish_hz", 10)))
            state = self.telemetry
            v = (state, state.version)
            now = time.time()
            # changed data at up to `hz`, and a keep-alive once a second so ages stay honest
            if links and (v != last_version or now - last_sent > 1.0):
                if self.telemetry_on or v != last_version:
                    payload = self._tablet_frame(state)
                    self._publish({"type": "telemetry", "telemetry": payload})
                    last_sent = now
                last_version = v
            self._pump_stop.wait(1.0 / hz)

    # -------------------------------------------------------------- LAN
    @property
    def client_count(self) -> int:
        return sum(link.client_count for link in (self.server, self.reverse) if link is not None)

    @property
    def connected_device_names(self) -> List[str]:
        """Human device names for the tray; never exposes ids or addresses."""
        ids = {device_id for link in (self.server, self.reverse) if link is not None
               for device_id in link.connected_device_ids}
        by_id = {str(device.get("id")): str(device.get("name") or "device") for device in self.devices.all()}
        return sorted({by_id.get(str(device_id), "device") for device_id in ids}, key=str.casefold)

    def start_lan(self) -> Optional[str]:
        """Start the device link; returns an error text or None (also kept in lan_error for the tray)."""
        with self._lan_lock:
            self.lan_error = self._start_lan()
            return self.lan_error

    def _start_lan(self) -> Optional[str]:
        """Both transports, always together: the PC's listener (device -> PC) and the connector to device
        listeners (PC -> device, when the device could not get in). The person never chooses."""
        self.stop_lan()
        lan = self.cfg["lan"]
        host = lan["bind"] if lan.get("bind") not in (None, "", "auto") else "0.0.0.0"
        if not bind_allowed(host):
            return f"will not listen on {host}: use this PC's own LAN address or \"auto\""
        from .config import data_dir
        srv = LanServer(host, int(lan["port"]), self.devices, self.pairing, self.lan_snapshot,
                        data_dir() / "tls", bonjour=bool(lan.get("bonjour", True)), name=lan.get("name"),
                        logging_enabled=self.diagnostic_logging_enabled)
        srv.on_command = self.controller.handle
        srv.on_set_channel = self.set_channel
        srv.on_paired = lambda dev: self._notify("paired")
        srv.on_connected = self._device_connected
        srv.on_hello = self._hello_messages
        error = None
        if srv.start():
            self.server = srv
        else:
            error = srv.error or "could not start"
        # The fallback starts even when the listener could not (port taken): then it is the only way in.
        self.start_reverse()
        self._notify("lan")
        return error

    def _hello_messages(self) -> List[Dict[str, Any]]:
        return [self.channels_message(), self.controller.catalogue()] + ([{**self.mode_msg, "route_edge": False}] if self.mode_msg else [])

    def _device_connected(self, dev_id: str) -> None:
        """A device logged in and its first data went out (either transport)."""
        self.last_connected = str(dev_id)
        self._notify("connected")

    def start_reverse(self) -> bool:
        with self._lan_lock:
            if self.reverse is not None:
                return True
            from .config import data_dir
            from .lanserver import LinkLog
            lan = self.cfg["lan"]
            reverse = ReverseConnector(self.devices, data_dir() / "tls", self.lan_snapshot, window=self.pairing,
                                       bonjour=bool(lan.get("bonjour", True)), name=lan.get("name"))
            reverse.on_command = self.controller.handle
            reverse.on_set_channel = self.set_channel
            reverse.on_hello = self._hello_messages
            reverse.on_paired = lambda dev: self._notify("paired")
            reverse.on_connected = self._device_connected
            # The same small, token-free link log as the listener: no codes, proofs, tokens or telemetry.
            reverse_log = self.server.link_log if self.server is not None else LinkLog(
                data_dir() / "logs" / "link.log", self.diagnostic_logging_enabled)

            def reverse_event(event: str) -> None:
                reverse_log.write(event)
                self._notify("lan")
            reverse.on_event = reverse_event
            ok = reverse.start()          # a discovery failure must not take the listener down
            self.reverse = reverse
            return ok

    def stop_lan(self) -> None:
        with self._lan_lock:
            srv, self.server = self.server, None  # detach first: the pump must not publish into a closing loop
            reverse, self.reverse = self.reverse, None
            self.pairing.close()
            if srv:
                srv.stop()
            if reverse:
                reverse.stop()
            self._notify("lan")

    def _lan_addresses_changed(self) -> None:
        """The advertised physical LAN addresses changed (Wi-Fi joined, cable plugged, hotspot on).

        The listener is bound to 0.0.0.0, so established device connections stay as they are; only the
        Bonjour announcement, the device discovery and the list of local subnets follow the new set.
        VPN, Tailscale, WSL and Hyper-V adapters are not in that set and therefore change nothing."""
        with self._lan_lock:
            for link in (self.server, self.reverse):
                if link is not None:
                    link.refresh_addresses()
        self._notify("lan")

    # ------------------------------------------------------------ pairing
    def open_pairing(self) -> Optional[str]:
        """A fresh code for one new device (valid 2 minutes, 5 tries); None if the link is off.

        Called again while the window is open, it replaces the old code (pairing.PairingWindow remembers
        it only to tell the device "out of date"). Either transport may carry the pairing."""
        if not (self.server or self.reverse):
            return None
        code = self.pairing.open()
        if self.server:
            self.server.pairing_window_event("opened")
        self._notify("pairing")
        return code

    def lan_addresses(self) -> List[str]:
        """What the pairing window shows to type on the phone: this PC's LAN address(es) and port."""
        srv = self.server
        if srv is None:
            return []
        return [f"{host}:{srv.port}" for host in srv.addresses if host != "127.0.0.1"]

    def close_pairing(self) -> None:
        self.pairing.close()
        if self.server:
            self.server.pairing_window_event("closed by owner")
        self._notify("pairing")

    def forget_device(self, dev_id: str) -> None:
        """Remove a paired device; it is disconnected at once and must pair again."""
        self.devices.remove(dev_id)
        if self.server:
            self.server.drop_device(dev_id)
        if self.reverse:
            self.reverse.drop_device(dev_id)
        self._notify("paired")

    def _tablet_frame(self, state):
        payload = state.snapshot()
        payload["channel"] = dict(self.active_channel)
        frames = payload["frames"]
        self.game_log.enrich(frames)
        if self._ship_class(frames) in self.cfg["control"].get("transform_classes", []):
            frames["transform_known"] = True
        return payload

    def lan_snapshot(self) -> Dict[str, Any]:
        return {"scan_msg": self._scan_msg(),
                "telemetry": (self._tablet_frame(self.telemetry)
                              if self.telemetry_on else None)}

    # --------------------------------------------------------- controls
    def set_control_allowed(self, allow: bool) -> None:
        self.cfg["control"]["allow"] = bool(allow)
        self.cfg.save()
        self.publish_controls()

    def publish_controls(self) -> None:
        self._publish(self.controller.catalogue())
        self._notify("controls")

    def _publish(self, message: Dict[str, Any]) -> None:
        for link in (self.server, self.reverse):
            if link:
                link.publish(message)

    # ------------------------------------------------------------ misc
    def _notify(self, what: str) -> None:
        for fn in list(self.listeners):
            try:
                fn(what)
            except Exception:
                pass

    def shutdown(self) -> None:
        self._pump_stop.set()
        self.stop_telemetry()
        self.stop_lan()
