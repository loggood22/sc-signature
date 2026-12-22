import pytest
import itertools
import time

import grpc
from google.protobuf import json_format

from tools.sim_telemetry import SERVICE, TelemetrySimulator


def client(simulator):
    channel = grpc.insecure_channel(f"127.0.0.1:{simulator.port}")
    messages = simulator.messages
    stream = channel.unary_stream(
        f"/{SERVICE}/TelemetryStream",
        request_serializer=messages["TelemetryStreamRequest"].SerializeToString,
        response_deserializer=messages["TelemetryStreamResponse"].FromString,
    )
    return channel, messages, stream


def frames(simulator, count):
    channel, messages, stream = client(simulator)
    try:
        return list(itertools.islice(stream(messages["TelemetryStreamRequest"]()), count))
    finally:
        channel.close()


def has_path(value, path):
    if not path:
        return True
    if isinstance(value, list):
        return any(has_path(item, path) for item in value)
    return isinstance(value, dict) and path[0] in value and has_path(value[path[0]], path[1:])


def test_tour_streams_dynamic_5_0_schema_and_all_new_fields():
    # A fast game clock keeps this end-to-end test under a second; output is still 300 Hz.
    simulator = TelemetrySimulator(port=0, hz=300, time_scale=100, scenario="tour")
    simulator.start()
    try:
        received = frames(simulator, 220)
    finally:
        simulator.stop()

    assert len(received) >= 20
    assert [frame.header.sequence for frame in received] == sorted(frame.header.sequence for frame in received)
    assert all(frame.HasField("header") and frame.HasField("game") for frame in received)
    assert all(frame.actor.state.HasField("operator_mode") for frame in received)
    assert all(frame.actor.state.HasField("location") for frame in received)
    assert all(frame.actor.state.HasField("tracked_contract") for frame in received)
    assert all(frame.game.HasField("debug") for frame in received)
    assert any(frame.HasField("vehicle") for frame in received)

    vehicle_frames = [frame.vehicle.state for frame in received if frame.HasField("vehicle")]
    assert any(state.HasField("shields") and state.HasField("health") and state.HasField("master_mode") for state in vehicle_frames)
    quantum = [state.quantum_travel.state for state in vehicle_frames if state.HasField("quantum_travel")]
    quantum_transitions = [state for index, state in enumerate(quantum) if not index or state != quantum[index - 1]]
    assert quantum_transitions[:5] == [1, 2, 3, 4, 5]  # OFF, IDLE, ALIGNING, TRAVELING, COOLDOWN
    assert any(frame.actor.state.operator_mode == 6 for frame in received)  # SCANNING
    assert any(frame.actor.state.operator_mode == 3 for frame in received)  # COMBAT
    assert any(state.master_mode.mode == 2 for state in vehicle_frames)     # SCM

    debug = received[0].game.debug
    assert debug.vram.used_mb < debug.vram.budget_mb
    assert 0 <= debug.network.packet_loss_percent < 1
    assert debug.server.fps > 20
    contract = received[0].actor.state.tracked_contract.details
    assert contract.objectives_completed < contract.objectives_total
    assert contract.current_objective.text and contract.ends_at_unix_ms

    # All additions called out by DIFF-vs-4.10.txt occur on the live stream,
    # not just in a synthetic message built directly by this test.
    payloads = [json_format.MessageToDict(frame, preserving_proto_field_name=True) for frame in received]
    new_5_0_paths = (
        "header.sequence", "header.game_time_unix_ms",
        "vehicle.state.shields.level", "vehicle.state.shields.faces", "vehicle.state.health",
        "vehicle.state.master_mode.mode", "vehicle.state.master_mode.spooled",
        "vehicle.state.quantum_travel.state", "vehicle.state.quantum_travel.spool_ratio",
        "vehicle.state.quantum_travel.calibration_ratio", "vehicle.state.quantum_travel.destination.id",
        "vehicle.state.quantum_travel.destination.display_name",
        "vehicle.state.quantum_travel.eta_seconds", "vehicle.state.quantum_travel.remaining_distance_m",
        "actor.state.operator_mode", "actor.state.location.hierarchy.id", "actor.state.location.hierarchy.display_name",
        "actor.state.location.jurisdiction.id", "actor.state.location.jurisdiction.display_name",
        "actor.state.location.armistice_zone", "actor.state.tracked_contract.revision",
        "actor.state.tracked_contract.details.contract_id", "actor.state.tracked_contract.details.title",
        "actor.state.tracked_contract.details.giver_name", "actor.state.tracked_contract.details.current_objective.text",
        "actor.state.tracked_contract.details.objectives_completed", "actor.state.tracked_contract.details.objectives_total",
        "actor.state.tracked_contract.details.ends_at_unix_ms", "actor.state.crime_stat", "actor.state.player_name",
        "game.state", "game.menu_open", "game.game_mode", "game.debug.fps", "game.debug.frame_time_ms",
        "game.debug.main_thread_ms", "game.debug.render_thread_ms", "game.debug.gpu_ms",
        "game.debug.vram.used_mb", "game.debug.vram.budget_mb", "game.debug.network.ping_ms",
        "game.debug.network.packet_loss_percent", "game.debug.network.bits_per_second_in",
        "game.debug.network.bits_per_second_out", "game.debug.server.fps", "game.debug.server.min_frame_time_ms",
        "game.debug.server.max_frame_time_ms", "game.debug.server.hitch_count", "game.debug.universe_time_unix_ms",
        "game.debug.shard_id", "game.debug.shard_name",
    )
    for path in new_5_0_paths:
        assert any(has_path(payload, path.split(".")) for payload in payloads), path


def test_4_10_stream_has_only_4_10_service_and_fields():
    simulator = TelemetrySimulator(port=0, schema="4.10", scenario="flight", hz=250)
    simulator.start()
    try:
        received = frames(simulator, 20)
    finally:
        simulator.stop()

    assert len(received) == 20
    response_fields = received[0].DESCRIPTOR.fields_by_name
    vehicle_fields = received[0].vehicle.state.DESCRIPTOR.fields_by_name
    actor_fields = received[0].actor.state.DESCRIPTOR.fields_by_name
    assert "header" not in response_fields and "game" not in response_fields
    assert not ({"shields", "health", "master_mode", "quantum_travel"} & set(vehicle_fields))
    assert not ({"operator_mode", "location", "tracked_contract", "crime_stat", "player_name"} & set(actor_fields))


def test_trigger_game_action_rules_and_catalogue():
    simulator = TelemetrySimulator(port=0)
    simulator.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{simulator.port}")
    messages = simulator.messages
    actions = channel.unary_unary(
        f"/{SERVICE}/ListTriggerableActions",
        request_serializer=messages["ListTriggerableActionsRequest"].SerializeToString,
        response_deserializer=messages["ListTriggerableActionsResponse"].FromString,
    )
    trigger = channel.unary_unary(
        f"/{SERVICE}/TriggerGameAction",
        request_serializer=messages["TriggerGameActionRequest"].SerializeToString,
        response_deserializer=messages["TriggerGameActionResponse"].FromString,
    )
    try:
        catalogue = actions(messages["ListTriggerableActionsRequest"]())
        assert len(catalogue.actions) == 191
        assert any(item.action_name == "v_toggle_landing_system" and item.category == "spaceship_movement" for item in catalogue.actions)
        assert any(item.action_name == "v_invoke_ping" and item.holdable for item in catalogue.actions)

        request = messages["TriggerGameActionRequest"](action_name="v_lights")
        assert trigger(request).status == 1
        assert trigger(request).status == 4
        time.sleep(0.26)
        assert trigger(messages["TriggerGameActionRequest"](action_name="not_a_game_action")).status == 2
        time.sleep(0.26)
        assert trigger(messages["TriggerGameActionRequest"](action_name="v_lights", hold_ms=100)).status == 6
        time.sleep(0.26)
        assert trigger(messages["TriggerGameActionRequest"](action_name="v_invoke_ping", hold_ms=100)).status == 1
    finally:
        channel.close()
        simulator.stop()

    inactive = TelemetrySimulator(port=0, map_inactive=True)
    inactive.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{inactive.port}")
    try:
        trigger = channel.unary_unary(
            f"/{SERVICE}/TriggerGameAction",
            request_serializer=inactive.messages["TriggerGameActionRequest"].SerializeToString,
            response_deserializer=inactive.messages["TriggerGameActionResponse"].FromString,
        )
        assert trigger(inactive.messages["TriggerGameActionRequest"](action_name="v_lights")).status == 3
    finally:
        channel.close()
        inactive.stop()


def test_record_and_replay_round_trip(tmp_path):
    recording = tmp_path / "tour.jsonl"
    recorder = TelemetrySimulator(port=0, scenario="combat", hz=200, record=recording)
    recorder.start()
    try:
        original = frames(recorder, 5)
    finally:
        recorder.stop()
    assert len(recording.read_text(encoding="utf-8").splitlines()) >= 5

    replay = TelemetrySimulator(port=0, replay=recording, hz=200)
    replay.start()
    try:
        repeated = frames(replay, 5)
    finally:
        replay.stop()
    assert [frame.SerializeToString() for frame in repeated] == [frame.SerializeToString() for frame in original]



def test_live_5_0_205_passphrase_is_required_and_bearer_is_accepted():
    """LIVE 5.0.205 (19.12.2026): without `authorization: Bearer <passphrase>` the game answers UNAUTHENTICATED."""
    import grpc
    from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc
    sim = TelemetrySimulator(port=0, hz=50, passphrase="p" * 64)
    port = sim.start()
    channel = grpc.insecure_channel(f"127.0.0.1:{port}")
    try:
        stub = api_pb2_grpc.GameTelemetryServiceStub(channel)
        with pytest.raises(grpc.RpcError) as no_pass:
            next(iter(stub.TelemetryStream(api_pb2.TelemetryStreamRequest(), timeout=3)))
        assert no_pass.value.code() == grpc.StatusCode.UNAUTHENTICATED
        assert "Bearer" in no_pass.value.details()
        call = stub.TelemetryStream(api_pb2.TelemetryStreamRequest(), timeout=3,
                                    metadata=[("authorization", "Bearer " + "p" * 64)])
        assert next(iter(call)).HasField("header")
        call.cancel()
    finally:
        channel.close()
        sim.stop()


def test_live_5_0_205_capture_replays_through_the_client():
    """A real LIVE 5.0.205 capture (19.12.2026, on foot, player name and balance replaced) goes through the
    same path as the game: simulator replay with the passphrase -> GrpcSource -> TelemetryState."""
    import time
    from pathlib import Path
    from sc_signature import telemetry as tm
    capture = Path(__file__).parent / "fixtures" / "live-5.0.205-onfoot.jsonl"
    sim = TelemetrySimulator(port=0, hz=50, replay=capture, passphrase="live")
    port = sim.start()
    st = tm.TelemetryState()
    src = tm.GrpcSource(f"127.0.0.1:{port}", st, retry_s=0.2, discover=False, passphrase=lambda: "live")
    try:
        src.start()
        deadline = time.time() + 5
        while time.time() < deadline and not ("actor" in st.frames and "game" in st.frames):
            time.sleep(0.05)
    finally:
        src.stop()
        sim.stop()
    actor = st.frames["actor"]["state"]
    assert actor["player_name"] == "Player"
    assert [h["display_name"] for h in actor["location"]["hierarchy"]][-1] == "New Babbage"
    assert actor["location"]["jurisdiction"]["display_name"] == "microTech"
    assert st.frames["game"]["state"] == "IN_GAME"


def test_whitelist_never_offers_dangerous_live_actions():
    """LIVE 5.0.205 offers 191 actions, some irreversible. None of these may ever become a tablet button."""
    import json
    from pathlib import Path
    from sc_signature import control
    live = {a["action_name"] for a in json.loads((Path(__file__).parent / "fixtures" / "live-5.0.205-actions.json").read_text())}
    dangerous = {"v_self_destruct", "v_eject", "v_emergency_exit", "v_jettison_volatile_cargo"}
    assert dangerous <= live
    assert not dangerous & {a.name for a in control.WHITELIST}
