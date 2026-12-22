"""Game telemetry: the local, read-only gRPC stream GameTelemetryService.TelemetryStream.

The schema (telemetry/proto/sc/game/telemetry/v1/*.proto) was rebuilt from the
descriptors inside the LIVE 4.10.201.48085 executable. The LIVE service has
exactly one method, a server stream; the client opens it and only reads. Nothing is
ever sent to the game besides the empty TelemetryStreamRequest.

The stream is not documented by CIG and may be switched off in LIVE; the
program works without it (OCR of the scanner only).
"""
from __future__ import annotations

import math
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

_GEN = Path(__file__).resolve().parent / "gen"
if str(_GEN) not in sys.path:
    sys.path.insert(0, str(_GEN))

from sc.game.telemetry.v1 import api_pb2, types_pb2  # noqa: E402

# `header` and `game` arrived in 5.0.  Keeping them in the same merged message
# makes the wire format forwards compatible: a 4.10 response simply has neither.
FRAMES = ("header", "game", "vehicle", "weapons", "actor", "force_feedback", "turret")

# --------------------------------------------------------------------------
# protobuf -> plain dict (snake_case names, short enum names)
# --------------------------------------------------------------------------

_enum_prefix_cache: Dict[str, str] = {}


def _enum_prefix(enum_desc) -> str:
    key = enum_desc.full_name
    if key not in _enum_prefix_cache:
        names = [v.name for v in enum_desc.values]
        prefix = names[0] if names else ""
        for n in names[1:]:
            while not n.startswith(prefix):
                prefix = prefix[:-1]
        cut = prefix.rfind("_")
        _enum_prefix_cache[key] = prefix[: cut + 1] if cut >= 0 else ""
    return _enum_prefix_cache[key]


def short_enum(enum_desc, number: int) -> str:
    v = enum_desc.values_by_number.get(number)
    if v is None:
        return str(number)
    return v.name[len(_enum_prefix(enum_desc)):]


def _is_repeated(f) -> bool:
    rep = getattr(f, "is_repeated", None)  # protobuf >= 6 (label() is deprecated there)
    if rep is not None:
        return bool(rep() if callable(rep) else rep)
    return f.label == f.LABEL_REPEATED


def to_dict(msg) -> Dict[str, Any]:
    """Every field that is set or has no presence (proto3 scalars: 0/false are real values)."""
    out: Dict[str, Any] = {}
    for f in msg.DESCRIPTOR.fields:
        repeated = _is_repeated(f)
        has_presence = (not repeated) and (f.message_type is not None or f.has_presence)
        if has_presence and not msg.HasField(f.name):
            continue
        val = getattr(msg, f.name)
        if msg.DESCRIPTOR.name in ("VideoMemory", "NetworkStats", "ServerPerformance", "GameDebugInfo"):
            if not has_presence and not val:  # no wire presence for default proto3 scalars
                continue
        if not repeated and not has_presence and isinstance(val, float) and val == 0.0:
            # In a present 5.0 gauge zero means empty, including a fully depleted shield.
            if msg.DESCRIPTOR.name not in ("VehicleShields", "VehicleQuantumTravel"):
                continue
        if not repeated and not has_presence and isinstance(val, str) and val == "":
            continue
        if repeated:
            out[f.name] = [_value(f, v) for v in val]
        else:
            v = _value(f, val)
            if v is None:
                continue  # not applicable (FLT_MAX / NaN)
            out[f.name] = v
    return out


def _value(f, v):
    if f.message_type is not None:
        return to_dict(v)
    if f.enum_type is not None:
        return short_enum(f.enum_type, v)
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v) or abs(v) >= 1e30:
            return None  # FLT_MAX = "not applicable" (e.g. altitude in space)
        return round(v, 4)
    return v


def humanize(frames: Dict[str, Any]) -> Dict[str, Any]:
    """Copy of the frames with readable names and explicit "not applicable" markers."""
    import copy
    from . import names
    out = copy.deepcopy(frames)
    st = out.get("vehicle", {}).get("state")
    if st:
        info = names.ship(st.get("class_name", ""), st.get("name", ""))
        st["display_name"] = info["display"]
        st["manufacturer_code"] = info["code"]
        st["manufacturer_name"] = st.get("manufacturer") or info["manufacturer"]
        st["theme"] = info["theme"]
        ins = st.get("flight", {}).get("instruments")
        if ins is not None:
            for k in [k for k, v in ins.items() if isinstance(v, float) and abs(v) >= 1e30]:
                del ins[k]
            # in space the game sends FLT_MAX for both altitudes (dropped by to_dict)
            if "altitude" not in ins and "radar_altitude" not in ins:
                ins["in_space"] = True
                # In space the game keeps sending the last heading (seen: 239.7-240 deg for an hour of
                # flying) and a vertical speed without a "down": both are meaningless there, so not shown.
                for k in ("heading", "vertical_speed_indicator"):
                    ins.pop(k, None)
    ast = out.get("actor", {}).get("state")
    if ast and ast.get("seat_name"):
        ast["seat_display"] = names.seat(ast["seat_name"])
    for w in out.get("weapons", {}).get("weapons", []) or []:
        if w.get("name"):
            w["display"] = names.item(w["name"])
    return out


# --------------------------------------------------------------------------
# Merged state: latest of every frame + recent events
# --------------------------------------------------------------------------

ON_FOOT = ("on_foot", "eva")       # out of any seat (a passenger seat or a turret is IN the ship)


class TelemetryState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.frames: Dict[str, Dict[str, Any]] = {}
        self.stamps: Dict[str, float] = {}
        self.events: List[Dict[str, Any]] = []
        self.status = "off"
        self.source = ""
        self.version = 0
        from .context import ContextTracker
        self.tracker = ContextTracker()
        self._humanized = None

    def apply(self, resp) -> None:
        now = time.time()
        with self._lock:
            for name in FRAMES:
                if resp.HasField(name):
                    self.frames[name] = to_dict(getattr(resp, name))
                    self.stamps[name] = now
            if resp.HasField("events"):
                for ev in resp.events.events:
                    self.events.append({"type": short_enum(ev.DESCRIPTOR.fields_by_name["type"].enum_type, ev.type),
                                        "time": now})
                self.events = self.events[-12:]
            self.version += 1

    def set_status(self, status: str, source: str = "") -> None:
        with self._lock:
            if status != self.status or source != self.source:
                self.status, self.source = status, source
                self.version += 1

    def snapshot(self) -> Dict[str, Any]:
        """The merged state for readers. The readable frames (a deep copy of every frame) are rebuilt only
        when a new frame arrived: several readers ask many times a second (plaque and threat frame,
        scanner, device link). Ages, events and the context are computed fresh on every call."""
        now = time.time()
        with self._lock:
            return self._snapshot(now)

    def _snapshot(self, now: float) -> Dict[str, Any]:
        age = {k: round(now - t, 2) for k, t in self.stamps.items()}
        events = [{"type": e["type"], "ago": round(now - e["time"], 1)} for e in self.events]
        context = self.tracker.update(self.frames, age, events)
        if self._humanized is None or self._humanized[0] != self.version:
            self._humanized = (self.version, humanize(self.frames))
        frames = dict(self._humanized[1])      # shared, read-only frame dicts; the top level is local
        if context in ON_FOOT:
            # out of the seat the game keeps sending the last ship: it is not "my ship" any more
            # (owner 22.11: "walking somewhere, and Aegis Idris-P hangs there"). Clients show ON FOOT,
            # the neutral theme and no maker logo; a seat brings the ship back at once.
            frames.pop("vehicle", None)
            age.pop("vehicle", None)
        return {
            "status": self.status,
            "source": self.source,
            "context": context,     # on_foot | eva | ship | vehicle | turret | seated | downed | dead | unknown
            "frames": frames,
            "age": age,
            "events": events,
        }


# --------------------------------------------------------------------------
# Sources
# --------------------------------------------------------------------------

DEFAULT_ADDRESS = "127.0.0.1:2942"   # LIVE 4.10.201 with grpc.client.server.enabled = 1 (seen 22.11.2026)


def loopback_only(address: str) -> str:
    """The game's stream is on this PC only: any other host in config.json is replaced by the default."""
    import ipaddress
    host, _, port = str(address).rpartition(":")
    try:
        ok = ipaddress.ip_address(host.strip("[]")).is_loopback and port.isdigit() and 0 < int(port) < 65536
    except ValueError:
        ok = False
    return address if ok else DEFAULT_ADDRESS


def game_listen_ports() -> List[int]:
    """TCP ports StarCitizen.exe listens on at 127.0.0.1 - only the list of ports, nothing else.

    Uses psutil when present; otherwise `netstat -ano` + `tasklist` (Windows)."""
    pids, ports = set(), set()
    try:
        import psutil  # type: ignore
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() == "starcitizen.exe":
                pids.add(p.pid)
        if pids:
            for c in psutil.net_connections(kind="tcp"):
                if c.pid in pids and c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.ip in ("127.0.0.1", "0.0.0.0", "::1", "::"):
                    ports.add(int(c.laddr.port))
        return sorted(ports)
    except Exception:
        pass
    if sys.platform != "win32":
        return []
    import subprocess
    try:
        flags = 0x08000000  # CREATE_NO_WINDOW
        tl = subprocess.run(["tasklist", "/FI", "IMAGENAME eq StarCitizen.exe", "/FO", "CSV", "/NH"],
                            capture_output=True, text=True, timeout=5, creationflags=flags).stdout
        for line in tl.splitlines():
            parts = [x.strip('"') for x in line.split('","')]
            if len(parts) > 1 and parts[1].isdigit():
                pids.add(int(parts[1]))
        if not pids:
            return []
        ns = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=5,
                            creationflags=flags).stdout
        for line in ns.splitlines():
            cols = line.split()
            if len(cols) >= 5 and cols[3].upper() == "LISTENING" and cols[4].isdigit() and int(cols[4]) in pids:
                host, _, port = cols[1].rpartition(":")
                if host in ("127.0.0.1", "0.0.0.0") and port.isdigit():
                    ports.add(int(port))
    except Exception:
        return []
    return sorted(ports)


def auth_metadata(passphrase: Optional[str]) -> Optional[List]:
    """5.0 LIVE: gRPC metadata `authorization: Bearer <passphrase>`. None when there is no passphrase."""
    return [("authorization", "Bearer " + passphrase)] if passphrase else None


def probe(address: str, timeout: float = 2.0, passphrase: Optional[str] = None) -> bool:
    """True when `address` answers TelemetryStream with at least one frame."""
    import grpc
    from sc.game.telemetry.v1 import api_pb2_grpc
    channel = grpc.insecure_channel(address)
    try:
        call = api_pb2_grpc.GameTelemetryServiceStub(channel).TelemetryStream(
            api_pb2.TelemetryStreamRequest(), timeout=timeout,
            **({"metadata": auth_metadata(passphrase)} if passphrase else {}))
        for _ in call:
            call.cancel()
            return True
        return False
    except Exception:
        return False
    finally:
        channel.close()


class GrpcSource:
    """Reads TelemetryStream from the game; reconnects every few seconds.

    If the configured address does not answer, the ports StarCitizen.exe
    listens on at 127.0.0.1 are tried (found via the OS port list).

    5.0 LIVE asks for a passphrase: `passphrase()` is called before every connection (USER.cfg is read
    fresh, so a changed passphrase is picked up on the next retry) and sent as `authorization: Bearer`.
    A missing or wrong one ends in the status "unauthenticated" - the one telemetry error the person can fix."""

    def __init__(self, address: str, state: TelemetryState, retry_s: float = 3.0,
                 discover: bool = True, on_found: Optional[Callable[[str], None]] = None,
                 on_actions: Optional[Callable[[Dict[str, bool]], None]] = None,
                 passphrase: Optional[Callable[[], Optional[str]]] = None,
                 before_connect: Optional[Callable[[], None]] = None) -> None:
        self.address = loopback_only(address)
        self.passphrase = passphrase or (lambda: None)
        self.state = state
        self.retry_s = retry_s
        self.discover = discover
        self.on_found = on_found
        self.on_actions = on_actions
        self.before_connect = before_connect
        self._stop = threading.Event()
        self._call = None
        self._thread: Optional[threading.Thread] = None
        self._failures = 0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="telemetry", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        call = self._call
        if call is not None:
            try:
                call.cancel()
            except Exception:
                pass

    def _rediscover(self) -> None:
        for port in game_listen_ports():
            addr = f"127.0.0.1:{port}"
            if addr != self.address and probe(addr, passphrase=self._secret()):
                self.address = addr
                if self.on_found:
                    self.on_found(addr)
                return

    def _secret(self) -> Optional[str]:
        try:
            return self.passphrase()
        except Exception:
            return None

    def _run(self) -> None:
        import grpc
        from sc.game.telemetry.v1 import api_pb2_grpc
        while not self._stop.is_set():
            if self.state.status != "unauthenticated":
                self.state.set_status("connecting", self.address)
            channel = grpc.insecure_channel(self.address)
            got = False
            try:
                if self.before_connect:
                    self.before_connect()
                meta = auth_metadata(self._secret())
                auth = {"metadata": meta} if meta else {}
                stub = api_pb2_grpc.GameTelemetryServiceStub(channel)
                # 5.0 exposes the game action map on the same loopback-only service.
                # Older 4.10 servers answer UNIMPLEMENTED; that deliberately leaves
                # the controller on its established local key-press path.
                if self.on_actions:
                    try:
                        reply = stub.ListTriggerableActions(api_pb2.ListTriggerableActionsRequest(), timeout=2, **auth)
                        self.on_actions({a.action_name: bool(a.holdable) for a in reply.actions})
                    except Exception:
                        self.on_actions({})
                self._call = stub.TelemetryStream(api_pb2.TelemetryStreamRequest(), **auth)
                if self._stop.is_set():
                    self._call.cancel()
                    break
                for resp in self._call:
                    if self._stop.is_set():
                        break
                    if not got:
                        self.state.set_status("live", self.address)
                        got = True
                        self._failures = 0
                    self.state.apply(resp)
                if not self._stop.is_set():
                    self.state.set_status("ended", self.address)
            except grpc.RpcError as e:
                if self._stop.is_set():
                    break
                code = e.code().name if hasattr(e, "code") and e.code() else "ERROR"
                self.state.set_status("unavailable" if code == "UNAVAILABLE" else code.lower(), self.address)
            except Exception:  # transport details can include authentication metadata
                self.state.set_status("error", self.address)
            finally:
                self._call = None
                channel.close()
            if not got and self.discover and not self._stop.is_set() and self.state.status != "unauthenticated":
                self._failures += 1
                if self._failures in (1, 3) or self._failures % 10 == 0:
                    self._rediscover()
            self._stop.wait(self.retry_s)
        self.state.set_status("off")


class DemoSource:
    """Synthetic frames through the same protobuf path, for viewing without the game."""

    def __init__(self, state: TelemetryState, hz: float = 10.0) -> None:
        self.state = state
        self.hz = hz
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="telemetry-demo", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        self.state.set_status("demo", "synthetic data")
        for resp in demo_frames():
            if self._stop.is_set():
                break
            self.state.apply(resp)
            self._stop.wait(1.0 / self.hz)
        self.state.set_status("off")


def demo_frames(ship: str = "MISC Prospector", manufacturer: str = "MISC") -> Iterator[Any]:
    """Endless plausible stream: a Prospector cruising, slowly burning fuel."""
    t = types_pb2
    A = t.VehicleAnnunciator
    states = [A.ANNUNCIATOR_STATE_NOMINAL] * 6 + [A.ANNUNCIATOR_STATE_MINOR_ON, A.ANNUNCIATOR_STATE_MAJOR_FLASHING,
                                                  A.ANNUNCIATOR_STATE_OFF, A.ANNUNCIATOR_STATE_MAJOR_ON]
    i = 0
    while True:
        s = i / 10.0
        r = api_pb2.TelemetryStreamResponse()
        vs = r.vehicle.state
        vs.name, vs.class_name, vs.manufacturer = ship, "MISC_Prospector", manufacturer
        vs.type = t.VEHICLE_TYPE_SPACESHIP
        vs.lights_enabled = (i // 300) % 2 == 0
        vs.doors.open_state = t.VehicleDoorState.DOOR_OPEN_STATE_CLOSED
        vs.doors.lock_state = t.VehicleDoorState.DOOR_LOCK_STATE_LOCKED
        fl = vs.flight
        fl.state.is_landed = False
        fl.state.gear = t.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED
        fl.state.vtol = t.VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED
        for name in ("ifcs_coupled", "ifcs_esp", "ifcs_g_safe", "ifcs_proximity_assist", "ifcs_core"):
            getattr(fl.settings, name).enabled = True
            getattr(fl.settings, name).active = True
        fl.settings.ifcs_cruise_mode.enabled = True
        fl.settings.ifcs_cruise_mode.active = (i // 200) % 2 == 1
        ins = fl.instruments
        ins.speed = 180 + 60 * math.sin(s / 7)
        ins.hydrogen_fuel = 0.92 - (0.0004 * i) % 0.8
        ins.quantum_fuel = 0.64 - 0.00005 * (i % 4000)
        ins.g_meter.current = 1.0 + 0.6 * math.sin(s / 3)
        ins.g_meter.max = 9.0
        ins.boost.engaged = (i // 50) % 6 == 0
        ins.boost.reserves = 0.5 + 0.5 * math.sin(s / 9)
        ins.boost.output = 1.0 if ins.boost.engaged else 0.0
        ins.altitude = 1450 + 300 * math.sin(s / 20)
        ins.radar_altitude = 380 + 120 * math.sin(s / 11)
        ins.vertical_speed_indicator = 300 / 20 * math.cos(s / 20)
        ins.atmospheric_density = 0.42
        ins.heading = (s * 3) % 360
        p = vs.power
        p.powerplants = p.engines = p.coolers = p.life_support = p.sensors = True
        p.shield_generators = p.shield_emitters = True
        p.weapons = (i // 250) % 2 == 0
        p.gravity_generators = True
        an = vs.annunciators
        for k, name in enumerate(("pwr", "wpn", "thr", "shld", "cool", "qdrv", "radr", "prox", "hit", "misl")):
            setattr(an, name, states[(k + i // 40) % len(states)] if k in (3, 7, 8) else A.ANNUNCIATOR_STATE_NOMINAL)
        w = r.weapons
        w.preset_index = 1
        w.preset_name = "Primary"
        for name, ready in (("Neutron Repeater S3", True),):
            ws = w.weapons.add()
            ws.name, ws.is_powered, ws.ready_to_fire, ws.contained_in_preset = name, True, ready, True
        c = w.countermeasures.add()
        c.type, c.amount = t.Countermeasures.COUNTERMEASURE_TYPE_DECOY, 8
        c = w.countermeasures.add()
        c.type, c.amount = t.Countermeasures.COUNTERMEASURE_TYPE_NOISE, 4
        a = r.actor
        a.vitals.health.current, a.vitals.health.max = 100 - (i % 600) / 30, 100
        a.vitals.oxygen.current, a.vitals.oxygen.max = 100, 100
        a.vitals.hunger.current, a.vitals.hunger.max = 62, 100
        a.vitals.thirst.current, a.vitals.thirst.max = 48, 100
        a.vitals.body_temperature.current, a.vitals.body_temperature.max = 36.8, 42
        a.vitals.heart_rate = 72 + 6 * math.sin(s / 4)
        a.vitals.gravity = 1.0
        a.vitals.pressure = 1.0
        a.state.locomotion = t.ACTOR_LOCOMOTION_STATE_SEATED
        a.state.crew_role = t.ACTOR_CREW_ROLE_PILOT
        a.state.seat_name = "Pilot seat"
        a.state.uec_balance = 1_284_550
        # 5.0-only fields.  These are intentionally synthetic too, so the PC
        # and both mobile demo tours exercise the exact same optional shapes.
        a.state.operator_mode = t.ACTOR_OPERATOR_MODE_FLIGHT
        a.state.player_name = "Demo Pilot"
        a.state.location.hierarchy.add().display_name = "Stanton"
        a.state.location.hierarchy.add().display_name = "Crusader"
        a.state.location.hierarchy.add().display_name = "Yela"
        a.state.location.jurisdiction.display_name = "Crusader Security"
        a.state.location.armistice_zone = False
        a.state.tracked_contract.details.title = "Demo delivery"
        a.state.tracked_contract.details.giver_name = "Covalex"
        a.state.tracked_contract.details.current_objective.text = "Deliver the package"
        a.state.tracked_contract.details.objectives_completed = 1
        a.state.tracked_contract.details.objectives_total = 3
        a.state.crime_stat = 0
        vs.shields.level = .82
        vs.shields.faces.extend([.86, .78, .81, .84])
        vs.health = .94
        vs.master_mode.mode = t.VEHICLE_MASTER_MODE_NAVIGATION
        vs.master_mode.spooled = True
        vs.quantum_travel.state = t.QUANTUM_TRAVEL_STATE_ALIGNING
        vs.quantum_travel.spool_ratio = .72
        vs.quantum_travel.calibration_ratio = .44
        vs.quantum_travel.destination.display_name = "ARC-L1"
        vs.quantum_travel.eta_seconds = 42
        vs.quantum_travel.remaining_distance_m = 12345678
        r.header.sequence = i
        r.header.game_time_unix_ms = int(time.time() * 1000)
        r.game.debug.network.ping_ms = 38
        r.game.debug.network.packet_loss_percent = .1
        r.game.debug.server.fps = 30
        r.game.debug.shard_name = "PTU Demo"
        a.environment.external_temperature = -12.5
        a.environment.ambient_radiation_rate = 0.02 + 0.01 * math.sin(s / 13)
        a.environment.breathable_atmosphere = False
        if i % 600 == 0:
            r.events.events.add().type = t.GameEvent.GAME_EVENT_TYPE_ACTOR_ENTER_SEAT
        yield r
        i += 1
