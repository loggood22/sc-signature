"""Telemetry: schema round-trip, dict conversion, and a real gRPC stream from a fake game."""
import time
from concurrent import futures

import grpc
import pytest

from sc_signature import telemetry as tm
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc, types_pb2


def test_short_enum_names():
    frame = next(tm.demo_frames())
    d = tm.to_dict(frame.vehicle)
    st = d["state"]
    assert st["type"] == "SPACESHIP"
    assert st["annunciators"]["pwr"] == "NOMINAL"
    assert st["flight"]["state"]["gear"] == "RETRACTED"
    assert st["doors"]["lock_state"] == "LOCKED"
    assert st["manufacturer"] == "MISC"


def test_presence_rules():
    r = api_pb2.TelemetryStreamResponse()
    r.vehicle.state.name = "Cutter"
    d = tm.to_dict(r.vehicle.state)
    assert "flight" not in d            # optional message not set -> absent
    assert d["lights_enabled"] is False  # proto3 scalar: false is a real value
    assert "doors" not in d


def test_state_merges_frames_and_events():
    st = tm.TelemetryState()
    gen = tm.demo_frames()
    st.apply(next(gen))
    r = api_pb2.TelemetryStreamResponse()
    r.events.events.add().type = types_pb2.GameEvent.GAME_EVENT_TYPE_ACTOR_DEAD
    st.apply(r)  # no vehicle in this response: the previous vehicle frame stays
    snap = st.snapshot()
    assert "vehicle" in snap["frames"] and "actor" in snap["frames"]
    assert snap["events"][-1]["type"] == "ACTOR_DEAD"


class FakeGame(api_pb2_grpc.GameTelemetryServiceServicer):
    def TelemetryStream(self, request, context):
        for i, frame in enumerate(tm.demo_frames()):
            if i >= 50 or not context.is_active():
                return
            yield frame
            time.sleep(0.01)


@pytest.fixture
def fake_game():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    api_pb2_grpc.add_GameTelemetryServiceServicer_to_server(FakeGame(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    yield f"127.0.0.1:{port}"
    server.stop(0)


def test_grpc_stream(fake_game):
    st = tm.TelemetryState()
    src = tm.GrpcSource(fake_game, st, retry_s=0.2)
    src.start()
    deadline = time.time() + 5
    while time.time() < deadline and "vehicle" not in st.frames:
        time.sleep(0.05)
    src.stop()
    assert st.frames["vehicle"]["state"]["name"] == "MISC Prospector"
    assert st.frames["actor"]["state"]["uec_balance"] == 1000000


def test_stop_during_rpc_creation_cancels_without_reading(monkeypatch):
    from unittest.mock import MagicMock, Mock
    src = tm.GrpcSource("127.0.0.1:1", tm.TelemetryState())
    call, channel = MagicMock(), Mock()
    def start_rpc(_):
        src.stop()
        return call
    monkeypatch.setattr(grpc, "insecure_channel", lambda _: channel)
    monkeypatch.setattr(api_pb2_grpc, "GameTelemetryServiceStub", lambda _: Mock(TelemetryStream=start_rpc))
    src._run()
    call.cancel.assert_called_once()
    call.__iter__.assert_not_called()
    channel.close.assert_called_once()


def test_stopped_source_cannot_clear_the_next_telemetry_session(monkeypatch):
    from unittest.mock import Mock
    from sc_signature import hub
    owner = hub.Hub.__new__(hub.Hub)
    owner._tsource = None
    monkeypatch.setattr(hub, "DemoSource", lambda state, hz: Mock())
    owner.start_telemetry(demo=True)
    old_state = owner.telemetry
    owner.start_telemetry(demo=True)
    owner.telemetry.set_status("demo")
    old_state.apply(next(tm.demo_frames()))
    old_state.set_status("off")
    assert owner.telemetry.status == "demo"
    assert not owner.telemetry.snapshot()["frames"]


def test_no_game_means_unavailable():
    st = tm.TelemetryState()
    src = tm.GrpcSource("127.0.0.1:1", st, retry_s=0.2)
    src.start()
    deadline = time.time() + 5
    while time.time() < deadline and st.status not in ("unavailable",):
        time.sleep(0.05)
    src.stop()
    assert st.status in ("unavailable", "off")


def test_readable_frames_are_rebuilt_only_for_a_new_frame(monkeypatch):
    import sc_signature.telemetry as T

    state = T.TelemetryState()
    for resp in T.demo_frames():
        state.apply(resp)
        break
    calls = []
    real = T.humanize
    monkeypatch.setattr(T, "humanize", lambda frames: calls.append(1) or real(frames))
    first, second = state.snapshot(), state.snapshot()
    assert len(calls) == 1 and first["frames"] == second["frames"]
    assert first is not second                       # ages and context are fresh per call
    state.apply(next(iter(T.demo_frames())))
    state.snapshot()
    assert len(calls) == 2


def test_passphrase_is_sent_and_a_wrong_one_is_reported_as_unauthenticated():
    """5.0 LIVE: the source sends the USER.cfg passphrase as Bearer; a wrong one is the 'unauthenticated' status."""
    from tools.sim_telemetry import TelemetrySimulator
    sim = TelemetrySimulator(port=0, hz=50, passphrase="right")
    port = sim.start()
    try:
        bad = tm.TelemetryState()
        src = tm.GrpcSource(f"127.0.0.1:{port}", bad, retry_s=0.2, discover=False, passphrase=lambda: "wrong")
        src.start()
        deadline = time.time() + 5
        while time.time() < deadline and bad.status != "unauthenticated":
            time.sleep(0.05)
        seen = bad.status
        src.stop()
        assert seen == "unauthenticated" and not bad.frames
        good = tm.TelemetryState()
        src = tm.GrpcSource(f"127.0.0.1:{port}", good, retry_s=0.2, discover=False, passphrase=lambda: "right")
        src.start()
        deadline = time.time() + 5
        while time.time() < deadline and "vehicle" not in good.frames:
            time.sleep(0.05)
        src.stop()
        assert "vehicle" in good.frames and "game" in good.frames
    finally:
        sim.stop()
