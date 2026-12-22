#!/usr/bin/env python3
"""Local, loopback-only simulator for Star Citizen telemetry.

The game does not offer reflection, so this intentionally builds its message
classes from the checked-in FileDescriptorProto text dumps.  It can therefore
be used next to a client that has generated classes for either supported game
schema without importing that client's code.
"""

from __future__ import annotations

import argparse
from concurrent import futures
import json
from pathlib import Path
import threading
import time
from typing import Any, Iterator

import grpc
from google.protobuf import descriptor_pb2, descriptor_pool, json_format, message_factory, text_format


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "sc.game.telemetry.v1"
SERVICE = f"{PACKAGE}.GameTelemetryService"
TOUR_SECONDS = 58.0


def load_schema(version: str) -> dict[str, type]:
    """Create dynamic message classes from a checked-in descriptor text dump."""
    if version not in {"4.10", "5.0"}:
        raise ValueError("schema must be 4.10 or 5.0")
    directory = ROOT / "telemetry" / f"schema-{version}"
    pool = descriptor_pool.DescriptorPool()
    for name in ("types.proto.txt", "api.proto.txt"):
        descriptor = descriptor_pb2.FileDescriptorProto()
        text_format.Parse((directory / name).read_text(encoding="utf-8"), descriptor)
        pool.Add(descriptor)
    names = (
        "TelemetryStreamRequest", "TelemetryStreamResponse",
        "TriggerGameActionRequest", "TriggerGameActionResponse",
        "ListTriggerableActionsRequest", "ListTriggerableActionsResponse",
    )
    result: dict[str, type] = {}
    for name in names:
        try:
            result[name] = message_factory.GetMessageClass(pool.FindMessageTypeByName(f"{PACKAGE}.{name}"))
        except KeyError:
            # 4.10 exposes TelemetryStream only.
            continue
    return result


def action_catalogue() -> list[tuple[str, str, bool]]:
    """Mirror the game catalogue, independently of the tablet's much smaller whitelist."""
    live = ROOT / "tests" / "fixtures" / "live-5.0.205-actions.json"
    return [(a["action_name"], a["category"], a["holdable"]) for a in json.loads(live.read_text(encoding="utf-8"))]


def _copy_location(target: Any, location_id: str, label: str) -> None:
    target.id = location_id
    target.display_name = label


class TelemetrySimulator:
    """A controllable simulator suitable for a CLI process and pytest alike."""

    def __init__(
        self,
        *,
        port: int = 2942,
        schema: str = "5.0",
        scenario: str = "tour",
        hz: float = 10.0,
        map_inactive: bool = False,
        record: str | Path | None = None,
        replay: str | Path | None = None,
        time_scale: float = 1.0,
        passphrase: str | None = None,
    ) -> None:
        if scenario not in {"tour", "foot", "flight", "quantum", "scan", "combat"}:
            raise ValueError("unknown scenario")
        if hz <= 0 or time_scale <= 0:
            raise ValueError("hz and time_scale must be positive")
        self.schema = schema
        self.scenario = scenario
        self.hz = hz
        self.time_scale = time_scale
        self.map_inactive = map_inactive
        # LIVE 5.0.205: every call must carry `authorization: Bearer <passphrase>`; None = no check (PTU builds)
        self.passphrase = passphrase
        self.messages = load_schema(schema)
        self.port = port
        self._server = grpc.server(futures.ThreadPoolExecutor(max_workers=8))
        self._stopped = threading.Event()
        self._started_at = 0.0
        self._contract_ends_at_unix_ms = int(time.time() * 1000) + 42 * 60 * 1000
        self._last_action_at = 0.0
        self._action_lock = threading.Lock()
        self._record_lock = threading.Lock()
        self._record_file = open(record, "a", encoding="utf-8") if record else None
        self._replay = self._read_replay(replay) if replay else []
        self.actions = action_catalogue()
        self._register_handlers()

    def _read_replay(self, filename: str | Path) -> list[Any]:
        response_type = self.messages["TelemetryStreamResponse"]
        frames: list[Any] = []
        with open(filename, encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if line.strip():
                    frame = response_type()
                    try:
                        json_format.Parse(line, frame)
                    except json_format.ParseError as exc:
                        raise ValueError(f"invalid replay line {line_number}: {exc}") from exc
                    frames.append(frame)
        if not frames:
            raise ValueError("replay file contains no frames")
        return frames

    def _register_handlers(self) -> None:
        request = self.messages["TelemetryStreamRequest"]
        response = self.messages["TelemetryStreamResponse"]
        handlers: dict[str, grpc.RpcMethodHandler] = {
            "TelemetryStream": grpc.unary_stream_rpc_method_handler(
                self.telemetry_stream, request_deserializer=request.FromString,
                response_serializer=response.SerializeToString,
            ),
        }
        if self.schema == "5.0":
            action_request = self.messages["TriggerGameActionRequest"]
            action_response = self.messages["TriggerGameActionResponse"]
            list_request = self.messages["ListTriggerableActionsRequest"]
            list_response = self.messages["ListTriggerableActionsResponse"]
            handlers["TriggerGameAction"] = grpc.unary_unary_rpc_method_handler(
                self.trigger_game_action, request_deserializer=action_request.FromString,
                response_serializer=action_response.SerializeToString,
            )
            handlers["ListTriggerableActions"] = grpc.unary_unary_rpc_method_handler(
                self.list_triggerable_actions, request_deserializer=list_request.FromString,
                response_serializer=list_response.SerializeToString,
            )
        self._server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(SERVICE, handlers),))

    def start(self) -> int:
        """Start on loopback and return the bound port (use port 0 in tests)."""
        bound_port = self._server.add_insecure_port(f"127.0.0.1:{self.port}")
        if not bound_port:
            raise OSError(f"could not bind 127.0.0.1:{self.port}")
        self.port = bound_port
        self._started_at = time.monotonic()
        self._contract_ends_at_unix_ms = int(time.time() * 1000) + 42 * 60 * 1000
        self._server.start()
        return self.port

    def stop(self, grace: float = 0.0) -> None:
        self._stopped.set()
        self._server.stop(grace).wait(grace + 2.0)
        if self._record_file:
            with self._record_lock:
                if not self._record_file.closed:
                    self._record_file.close()

    def _authorize(self, context: grpc.ServicerContext) -> None:
        """The game's own answer when the passphrase is missing or wrong (LIVE 5.0.205, seen 19.12.2026)."""
        if not self.passphrase:
            return
        sent = dict(context.invocation_metadata() or ()).get("authorization", "")
        if sent != "Bearer " + self.passphrase:
            context.abort(grpc.StatusCode.UNAUTHENTICATED,
                          "Missing or wrong telemetry passphrase. Send 'authorization: Bearer <passphrase>'.")

    def telemetry_stream(self, _request: Any, context: grpc.ServicerContext) -> Iterator[Any]:
        self._authorize(context)
        index = 0
        next_frame_at = time.monotonic()
        while not self._stopped.is_set() and context.is_active():
            if self._replay:
                frame = self.messages["TelemetryStreamResponse"]()
                frame.CopyFrom(self._replay[index % len(self._replay)])
            else:
                elapsed = (time.monotonic() - self._started_at) * self.time_scale
                frame = self.frame_at(elapsed, index + 1)
            self._record_frame(frame)
            yield frame
            index += 1
            next_frame_at += 1.0 / self.hz
            delay = next_frame_at - time.monotonic()
            if delay > 0:
                self._stopped.wait(delay)
            else:
                next_frame_at = time.monotonic()

    def _record_frame(self, frame: Any) -> None:
        if not self._record_file:
            return
        payload = json_format.MessageToJson(frame, preserving_proto_field_name=True)
        with self._record_lock:
            self._record_file.write(payload.replace("\n", " ") + "\n")
            self._record_file.flush()

    def list_triggerable_actions(self, _request: Any, _context: grpc.ServicerContext) -> Any:
        self._authorize(_context)
        response = self.messages["ListTriggerableActionsResponse"]()
        for name, category, holdable in self.actions:
            item = response.actions.add()
            item.action_name, item.category, item.holdable = name, category, holdable
        return response

    def trigger_game_action(self, request: Any, _context: grpc.ServicerContext) -> Any:
        self._authorize(_context)
        known = {name: holdable for name, _category, holdable in self.actions}
        now = time.monotonic()
        with self._action_lock:
            rate_limited = now - self._last_action_at < 0.250
            self._last_action_at = now
        if request.action_name not in known:
            status, message = 2, "unknown action"
        elif rate_limited:
            status, message = 4, "rate limited"
        elif self.map_inactive:
            status, message = 3, "map inactive"
        elif request.HasField("hold_ms") and request.hold_ms and not known[request.action_name]:
            status, message = 6, "action does not support hold"
        else:
            status, message = 1, "triggered"
        print(f"TriggerGameAction action={request.action_name!r} hold_ms={request.hold_ms if request.HasField('hold_ms') else '-'} status={message}", flush=True)
        response = self.messages["TriggerGameActionResponse"]()
        response.status, response.message = status, message
        return response

    def phase_at(self, elapsed: float) -> tuple[str, float]:
        """Return a named phase and its seconds from phase start."""
        if self.scenario == "foot":
            return "foot", elapsed
        if self.scenario == "flight":
            return "takeoff", elapsed
        if self.scenario == "scan":
            return "scan", elapsed
        if self.scenario == "combat":
            return "combat", elapsed
        if self.scenario == "quantum":
            return self._quantum_phase(elapsed % 17.0)
        point = elapsed % TOUR_SECONDS
        phases = (
            ("foot", 5.0), ("board", 3.0), ("takeoff", 6.0),
            ("quantum_off", 1.0), ("quantum_idle", 2.0), ("quantum_align", 3.0),
            ("quantum_travel", 8.0), ("quantum_cooldown", 3.0),
            ("scan", 10.0), ("combat", 10.0), ("land", 4.0), ("exit", 3.0),
        )
        for name, duration in phases:
            if point < duration:
                return name, point
            point -= duration
        return "foot", 0.0  # unreachable, protects rounding at the loop boundary

    @staticmethod
    def _quantum_phase(point: float) -> tuple[str, float]:
        for name, duration in (("quantum_off", 1.0), ("quantum_idle", 2.0), ("quantum_align", 3.0),
                               ("quantum_travel", 8.0), ("quantum_cooldown", 3.0)):
            if point < duration:
                return name, point
            point -= duration
        return "quantum_off", 0.0

    def frame_at(self, elapsed: float, sequence: int) -> Any:
        """Build one plausible frame.  All additions in the 5.0 schema are populated."""
        response = self.messages["TelemetryStreamResponse"]()
        phase, phase_time = self.phase_at(elapsed)
        in_ship = phase not in {"foot", "exit"}
        in_quantum = phase.startswith("quantum_")
        combat = phase == "combat"

        # Fields shared by both versions are deliberately useful on foot too.
        actor = response.actor
        actor.vitals.health.current, actor.vitals.health.max = 100.0, 100.0
        actor.vitals.oxygen.current, actor.vitals.oxygen.max = 99.0, 100.0
        actor.vitals.hunger.current, actor.vitals.hunger.max = 72.0, 100.0
        actor.vitals.thirst.current, actor.vitals.thirst.max = 68.0, 100.0
        actor.vitals.body_temperature.current, actor.vitals.body_temperature.max = 36.8, 42.0
        actor.vitals.heart_rate = 74.0 if combat else 68.0
        actor.vitals.gravity, actor.vitals.pressure = 1.0, 1.0
        actor.environment.external_temperature = 18.0
        actor.environment.ambient_radiation_rate = 0.02
        actor.environment.breathable_atmosphere = True
        actor.state.locomotion = 3 if in_ship else 1  # SEATED / ON_FOOT
        actor.state.crew_role = 1 if in_ship else 0   # PILOT / unspecified
        actor.state.seat_name = "Pilot Seat" if in_ship else ""
        actor.state.uec_balance = 125000

        if self.schema == "5.0":
            header = response.header
            header.sequence = sequence
            header.game_time_unix_ms = 1_735_689_600_000 + int(elapsed * 1000)
            state = actor.state
            state.operator_mode = {
                "scan": 6, "combat": 3, "quantum_travel": 8,
            }.get(phase, 2 if in_ship else 1)
            _copy_location(state.location.hierarchy.add(), "stanton", "Stanton")
            _copy_location(state.location.hierarchy.add(), "microtech", "microTech")
            _copy_location(state.location.jurisdiction, "mt-protection", "microTech Protection Services")
            state.location.armistice_zone = phase in {"foot", "board", "land", "exit"}
            state.tracked_contract.revision = 3
            contract = state.tracked_contract.details
            contract.contract_id = "sim-delivery-001"
            contract.title = "Delivery: Port Tressler"
            contract.giver_name = "Covalex"
            contract.current_objective.text = "Deliver the package to Port Tressler"
            contract.objectives_completed, contract.objectives_total = (1 if in_ship else 0), 2
            contract.ends_at_unix_ms = self._contract_ends_at_unix_ms
            # A non-zero value makes the proto3 scalar observable in captures.
            state.crime_stat, state.player_name = 1, "Telemetry Pilot"
            game = response.game
            game.state, game.menu_open, game.game_mode = 3, phase == "exit", "Arena Commander Free Flight"
            debug = game.debug
            debug.fps, debug.frame_time_ms = 59.8, 16.7
            debug.main_thread_ms, debug.render_thread_ms, debug.gpu_ms = 7.1, 5.4, 11.2
            debug.vram.used_mb, debug.vram.budget_mb = 7420, 12288
            debug.network.ping_ms, debug.network.packet_loss_percent = 42.0, 0.1
            debug.network.bits_per_second_in, debug.network.bits_per_second_out = 55000, 18000
            debug.server.fps, debug.server.min_frame_time_ms, debug.server.max_frame_time_ms = 29.8, 28.0, 39.0
            debug.server.hitch_count, debug.universe_time_unix_ms = 1, header.game_time_unix_ms
            debug.shard_id, debug.shard_name = "sim-stanton-01", "Stanton Simulator"

        if in_ship:
            self._fill_vehicle(response, phase, phase_time, elapsed, in_quantum, combat)
        return response

    def _fill_vehicle(self, response: Any, phase: str, phase_time: float, elapsed: float,
                      in_quantum: bool, combat: bool) -> None:
        state = response.vehicle.state
        state.name, state.class_name, state.manufacturer, state.type = "Drake Cutlass Black", "DRAK_Cutlass_Black", "Drake", 1
        state.lights_enabled = True
        state.doors.open_state, state.doors.lock_state = 2, 2
        state.flight.state.is_landed = phase in {"board", "land"}
        state.flight.state.gear = 3 if phase in {"board", "land"} else 1
        state.flight.settings.ifcs_coupled.enabled, state.flight.settings.ifcs_coupled.active = True, True
        state.flight.settings.ifcs_esp.enabled, state.flight.settings.ifcs_esp.active = True, True
        state.flight.settings.ifcs_cruise_mode.enabled = True
        state.flight.settings.ifcs_cruise_mode.active = phase in {"takeoff", "quantum_travel"}
        state.flight.settings.advanced_hud_enabled_nav = not combat
        state.flight.settings.advanced_hud_enabled_scm = combat
        instruments = state.flight.instruments
        if phase == "takeoff":
            speed, altitude = min(250.0, 20.0 + phase_time * 38.0), 20.0 + phase_time * 110.0
        elif in_quantum:
            speed, altitude = (950000.0 if phase == "quantum_travel" else 0.0), 0.0
        elif combat:
            speed, altitude = 315.0, 900.0
        elif phase == "scan":
            speed, altitude = 85.0, 1100.0
        else:
            speed, altitude = 0.0, 0.0
        instruments.speed, instruments.hydrogen_fuel, instruments.quantum_fuel = speed, 72.0, 54.0
        instruments.g_meter.current, instruments.g_meter.max = (2.4 if phase == "takeoff" else 1.0), 9.0
        instruments.boost.engaged = phase == "takeoff" and phase_time > 2.0
        instruments.boost.output, instruments.boost.reserves = (0.85 if instruments.boost.engaged else 0.0), 0.76
        instruments.altitude, instruments.radar_altitude, instruments.vertical_speed_indicator = altitude, max(0.0, altitude - 40.0), 12.0 if phase == "takeoff" else 0.0
        instruments.atmospheric_density, instruments.heading = (0.41 if altitude else 0.0), (42.0 + elapsed * 3.0) % 360.0

        if self.schema != "5.0":
            return
        state.health = 0.82 if combat else 0.96
        base_shield = min(0.98, 0.55 + phase_time * 0.06) if combat else 0.98
        state.shields.level = base_shield
        state.shields.faces.extend([base_shield, max(0.35, base_shield - 0.18), base_shield, max(0.35, base_shield - 0.08)])
        state.master_mode.mode = 2 if combat else 1  # SCM / NAVIGATION
        state.master_mode.spooled = in_quantum
        if in_quantum:
            quantum = state.quantum_travel
            qstate = {"quantum_off": 1, "quantum_idle": 2, "quantum_align": 3,
                      "quantum_travel": 4, "quantum_cooldown": 5}[phase]
            quantum.state = qstate
            quantum.spool_ratio = min(1.0, phase_time / 3.0) if phase in {"quantum_idle", "quantum_align"} else (1.0 if phase == "quantum_travel" else 0.0)
            quantum.calibration_ratio = min(1.0, phase_time / 3.0) if phase == "quantum_align" else (1.0 if phase in {"quantum_travel", "quantum_cooldown"} else 0.0)
            _copy_location(quantum.destination, "port-tressler", "Port Tressler")
            remaining = max(0.0, 820_000_000.0 * (1.0 - phase_time / 8.0)) if phase == "quantum_travel" else 820_000_000.0
            quantum.eta_seconds, quantum.remaining_distance_m = remaining / 95_000_000.0, remaining


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=2942, help="loopback port (default: 2942)")
    parser.add_argument("--schema", choices=("5.0", "4.10"), default="5.0")
    parser.add_argument("--scenario", choices=("tour", "foot", "flight", "quantum", "scan", "combat"), default="tour")
    parser.add_argument("--hz", type=float, default=10.0, help="frames per second (default: 10)")
    parser.add_argument("--map-inactive", action="store_true")
    parser.add_argument("--record", metavar="FILE.jsonl")
    parser.add_argument("--replay", metavar="FILE.jsonl")
    parser.add_argument("--duration", type=float, help="stop after this many wall-clock seconds")
    parser.add_argument("--time-scale", type=float, default=1.0, help=argparse.SUPPRESS)
    parser.add_argument("--passphrase", help="require 'authorization: Bearer <passphrase>' like LIVE 5.0.205")
    return parser


def main(argv: list[str] | None = None) -> int:
    options = build_parser().parse_args(argv)
    # duration is a CLI lifecycle setting, not part of the server constructor.
    duration = options.duration
    kwargs = vars(options).copy()
    kwargs.pop("duration")
    simulator = TelemetrySimulator(**kwargs)
    simulator.start()
    print(f"SC telemetry simulator {options.schema} on 127.0.0.1:{simulator.port} ({options.scenario}, {options.hz:g} Hz)", flush=True)
    began = time.monotonic()
    try:
        while duration is None or time.monotonic() - began < duration:
            time.sleep(min(0.2, max(0.0, duration - (time.monotonic() - began)) if duration is not None else 0.2))
    except KeyboardInterrupt:
        pass
    finally:
        simulator.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

