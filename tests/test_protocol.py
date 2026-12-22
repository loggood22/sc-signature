"""The shared protocol samples (shared/protocol) are made by the PC code and are current; the apps
decode the same files in their own unit tests (docs/PROTOCOL.md)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "shared" / "protocol"


def load(name):
    return json.loads((P / f"{name}.json").read_text(encoding="utf-8"))


def test_samples_are_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_protocol_samples.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_documented_type_has_a_sample():
    doc = (ROOT / "docs" / "PROTOCOL.md").read_text(encoding="utf-8")
    types = {load(n)["type"] for n in ("challenge", "pair", "paired", "login", "hello", "status", "error_not_paired",
                                         "scan", "telemetry", "controls", "command", "command_result", "mode", "channels",
                                         "set_channel")}
    for t in types:
        assert f"`{t}`" in doc, t


def test_channel_samples_describe_a_settings_message_and_the_echoed_build():
    channels, selected = load("channels"), load("set_channel")
    assert selected == {"type": "set_channel", "channel": "PTU"}
    assert channels["active"] == {"channel": "PTU", "version": "5.0.202.46035"}
    assert [item["channel"] for item in channels["available"]] == ["auto", "LIVE", "PTU", "EPTU"]


def test_themes_file():
    t = json.loads((ROOT / "shared" / "themes.json").read_text(encoding="utf-8"))["themes"]
    ids = [x["id"] for x in t]
    assert ids[0] == "default" and "gatac" in ids and len(set(ids)) == len(ids)
    for x in t:
        styled = x["font"] or x["slant"] or x["segmented"] or x["chevrons"] or x["glow"]
        # cockpit styling only where checked against the owner's cockpit shots (Gatac so far)
        assert bool(styled) == x["verified"], x["id"]
    assert [x["id"] for x in t if x["verified"]] == ["gatac"]


def test_tab_is_decided_on_the_pc():
    from sc_signature.hub import Hub
    assert Hub.tab_for("scanning", "SCN", "ship") == "scanner"
    assert Hub.tab_for(None, "GUN", "ship") == "ship"
    assert Hub.tab_for(None, None, "on_foot") == "body"
    assert Hub.tab_for(None, None, "ship") == "ship"
    assert Hub.tab_for("scanning", None, "on_foot") == "body"   # leaving the seat wins


def test_pairing_vectors_are_current():
    """shared/pairing_vectors.json: the Android test and the iOS check compute the same numbers."""
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_pairing_vectors.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    from sc_signature import pairing as Pg
    v = json.loads((ROOT / "shared" / "pairing_vectors.json").read_text())
    for bad in v["not_codes"]:
        assert Pg.normalize_code(bad) is None
    assert [c["code"] for c in v["cases"]] == ["K7QM4XRT", "K7QM4XRT", "00111ZZZ"]   # O->0, I/L->1, case, dash


def test_live_edges_keep_v2_tab_names():
    from sc_signature.hub import Hub
    from sc_signature.lanserver import PROTOCOL_VERSION

    assert PROTOCOL_VERSION == load("challenge")["v"] == load("hello")["v"] == 4
    assert load("telemetry")["telemetry"]["frames"]["game"]["debug"]["fps"] > 0
    hub = Hub.__new__(Hub)
    hub._last_mode_key = hub._vehicle_class = hub._seat = None
    messages = []
    hub._publish = messages.append
    for op in ("FLIGHT", "SCANNING", "MINING", "SALVAGE", "TURRET", "MISSILE",
               "QUANTUM_NAVIGATION", "REFUEL", "COMBAT", "FLIGHT"):
        tab = Hub.tab_for(None, op, "ship")
        assert tab == ("scanner" if op == "SCANNING" else "ship")
        hub._announce(tab, None, op, "ship")
        hub._announce(tab, None, op, "seated")
        assert [m["route_edge"] for m in messages[-2:]] == [True, False]
    assert Hub.tab_for(None, None, "on_foot") == "body"


def test_live_walk_has_location_and_menu_without_debug_or_contract():
    from google.protobuf import json_format
    from sc_signature.telemetry import TelemetryState, api_pb2

    capture = ROOT / "tests" / "fixtures" / "live-5.0.205-onfoot.jsonl"
    state = TelemetryState()
    menus = set()
    lines = capture.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 130
    for row in lines:
        state.apply(json_format.Parse(row, api_pb2.TelemetryStreamResponse()))
        frames = state.snapshot()["frames"]
        actor = frames["actor"]["state"]
        location = actor["location"]
        assert location["hierarchy"][-1]["display_name"] == "New Babbage"
        assert location["jurisdiction"]["display_name"] == "microTech"
        assert "tracked_contract" not in actor
        assert frames["game"]["state"] == "IN_GAME" and "debug" not in frames["game"]
        menus.add(frames["game"]["menu_open"])
    assert menus == {True, False}


def test_empty_ship_gauges_survive_without_inventing_debug_numbers():
    from sc_signature.telemetry import api_pb2, to_dict

    frame = api_pb2.TelemetryStreamResponse()
    frame.vehicle.state.shields.level = 0
    frame.vehicle.state.quantum_travel.spool_ratio = 0
    frame.game.debug.network.ping_ms = 0
    state = to_dict(frame.vehicle.state)
    assert state["shields"]["level"] == state["quantum_travel"]["spool_ratio"] == 0
    assert "ping_ms" not in to_dict(frame.game)["debug"]["network"]


def test_both_catalogues_and_legacy_reverse_frame_limit():
    from sc_signature.lanserver import tablet_json
    from sc_signature.control import ADDED_NAMES, DURATION_ACTIONS

    controls = load("controls")
    legacy = tablet_json(controls, False)
    assert len(legacy.encode()) < 16 * 1024
    old = [b for g in json.loads(legacy)["groups"] for b in g["buttons"]]
    new = [b for g in json.loads(tablet_json(controls, True))["groups"] for b in g["buttons"]]
    assert len(old) == 52 and len(new) == 142
    assert not any("holdable" in b or b["action"] in ADDED_NAMES for b in old)
    assert {b["action"] for b in new if b["holdable"]} == DURATION_ACTIONS
    telemetry = load("telemetry")
    assert "missions" not in json.loads(tablet_json(telemetry, False))["telemetry"]["frames"]["actor"]["state"]
    assert json.loads(tablet_json(telemetry, True)) == telemetry
    assert load("pair")["v"] == load("login")["v"] == 4
