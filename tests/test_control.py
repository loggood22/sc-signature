"""iPad controls: whitelist, bindings, refusals, rate limit, exactly one press."""
import asyncio
import json
from pathlib import Path

import pytest

from sc_signature import control as C

ROOT = Path(__file__).resolve().parent.parent
from sc_signature.sendinput import RecordingSender, execute_plan, plan, supported

FIX = Path(__file__).parent / "fixtures" / "synthetic_actionmaps.xml"


class Cfg(dict):
    def save(self):
        pass


def cfg(allow=True):
    return Cfg(control={"allow": allow, "actionmaps": str(FIX)})


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def make(allow=True, fg=True):
    clock = Clock()
    sender = RecordingSender()
    c = C.Controller(cfg(allow), sender, lambda: fg, clock=clock)
    return c, sender, clock


def test_parse_inputs():
    assert C.parse_input("kb1_rctrl+n") == ("rctrl", "n")
    assert C.parse_input("f6+lalt") == ("lalt", "f6")
    assert C.parse_input("kb1_ ") == () and C.parse_input("") == ()


def test_owner_actionmaps_override_defaults():
    t = C.bindings(FIX)
    assert t["v_open_all_doors"] == C.Binding(("mouse4",), "yours")
    assert t["v_close_all_doors"] == C.Binding(("mouse5",), "yours")
    assert t["v_unlock_all_doors"] == C.Binding(("insert",), "yours")
    assert t["v_toggle_landing_system"] == C.Binding(("n",), "default")
    assert t["v_flightready"] == C.Binding(("ralt", "r"), "default")
    assert not t["v_ifcs_toggle_esp"].bound and t["v_ifcs_toggle_esp"].text == "no key bound"


def test_missing_file_means_game_defaults():
    t = C.bindings(Path("/nonexistent/actionmaps.xml"))
    assert all(b.source == "default" for b in t.values())


def test_whitelist_has_no_hold_actions():
    names = {a.name for a in C.WHITELIST}
    assert "v_autoland" not in names and "v_toggle_qdrive_engagement" not in names
    assert "v_master_mode_cycle_long" not in names
    assert not any(name.endswith(("_max", "_min")) for name in names if name.startswith("v_engineering_assignment_"))


def test_power_pips_are_short_press_defaults_and_emotes_require_game_bindings():
    t = C.bindings(Path("/nonexistent/actionmaps.xml"))
    assert t["v_engineering_assignment_weapons_increase"] == C.Binding(("f5",), "default")
    assert t["v_engineering_assignment_weapons_decrease"] == C.Binding(("lalt", "f5"), "default")
    assert t["v_engineering_assignment_engine_increase"] == C.Binding(("f6",), "default")
    assert t["v_engineering_assignment_engine_decrease"] == C.Binding(("lalt", "f6"), "default")
    assert t["v_engineering_assignment_shields_increase"] == C.Binding(("f7",), "default")
    assert t["v_engineering_assignment_shields_decrease"] == C.Binding(("lalt", "f7"), "default")
    assert t["v_engineering_assignment_reset"] == C.Binding(("f8",), "default")
    assert all(not t[a.name].bound for a in C.WHITELIST if a.group == "Emotes")


def test_one_command_is_exactly_one_press():
    c, s, _ = make()
    ok, why = c.handle("v_toggle_landing_system")
    assert ok and s.presses == 1
    assert s.events == [("down", "n"), ("hold", ""), ("up", "n")]


def test_modifier_order():
    assert plan(("ralt", "r")) == [("down", "ralt"), ("down", "r"), ("hold", ""), ("up", "r"), ("up", "ralt")]
    assert plan(("mwheel_down",)) == [("wheel", "mwheel_down")]
    assert supported(("mouse4",)) and not supported(("joy_btn3",))


def test_failed_chord_releases_every_key_that_went_down():
    events = []

    def emit(kind, key):
        events.append((kind, key))
        if (kind, key) == ("down", "f5"):
            raise OSError("simulated SendInput failure")

    with pytest.raises(OSError):
        execute_plan(("lalt", "f5"), emit, sleep=lambda _: None)
    assert events == [("down", "lalt"), ("down", "f5"), ("up", "lalt")]


@pytest.mark.parametrize("allow,fg,action,reason", [
    (False, True, "v_toggle_landing_system", "off on the PC"),
    (True, False, "v_toggle_landing_system", "not the active window"),
    (True, True, "v_autoland", "not an allowed action"),
    (True, True, "rm -rf", "not an allowed action"),
    (True, True, "v_ifcs_toggle_esp", "no key bound"),
])
def test_refusals_send_nothing(allow, fg, action, reason):
    c, s, _ = make(allow, fg)
    ok, why = c.handle(action)
    assert not ok and reason in why and s.presses == 0
    assert c.log[0]["ok"] is False


def test_rate_limit_drops_extra_and_never_queues():
    c, s, clock = make()
    assert c.handle("v_lights")[0]
    clock.t += 0.10
    ok, why = c.handle("v_lights")
    assert not ok and "too fast" in why
    clock.t += 0.10                     # 200 ms after the first: allowed again, and only once
    assert c.handle("v_lights")[0]
    assert s.presses == 2


def test_catalogue_groups_and_labels():
    c, _, _ = make(allow=False)
    cat = c.catalogue()
    assert cat["allowed"] is False and [g["name"] for g in cat["groups"]] == list(C.GROUPS)
    doors = next(b for g in cat["groups"] for b in g["buttons"] if b["action"] == "v_open_all_doors")
    assert doors["binding"] == "Mouse 4" and doors["source"] == "yours"


def test_commands_only_after_pairing(tmp_path):
    """Over the network: a command before pairing closes the link; after it, one result per command."""
    from lanclient import open_ws, pair

    from sc_signature import pairing
    from sc_signature.lanserver import LanServer
    c, s, _ = make()
    srv = LanServer("127.0.0.1", 0, pairing.DeviceStore(Cfg(lan={"devices": []})), pairing.PairingWindow(),
                    lambda: {"scan_msg": {}, "telemetry": None}, tmp_path / "tls", bonjour=False)
    srv.on_command = c.handle
    srv.on_hello = lambda: [c.catalogue()]
    assert srv.start()

    async def run():
        ws = await open_ws(srv.port, "/")          # not paired: the first message is a command
        assert json.loads(await ws.recv())["type"] == "challenge"
        await ws.send(json.dumps({"type": "command", "action": "v_lights"}))
        reply = json.loads(await ws.recv())
        assert reply["type"] == "error"
        await ws.close()
        assert s.presses == 0
        ws, _ = await pair(srv.port, srv.window.open())
        types = [json.loads(await ws.recv())["type"] for _ in range(3)]
        assert types == ["hello", "scan", "controls"]
        await ws.send(json.dumps({"type": "command", "action": "v_lights", "id": 7}))
        r = json.loads(await asyncio.wait_for(ws.recv(), 3))
        while r["type"] != "command_result":
            r = json.loads(await asyncio.wait_for(ws.recv(), 3))
        assert r["ok"] and r["id"] == 7
        await ws.close()
        assert s.presses == 1
        assert c.log[0]["source"] == "Test iPad"      # the PC's log names the device

    try:
        asyncio.run(run())
    finally:
        srv.stop()


def test_foreground_answer_is_cached_per_window(monkeypatch):
    import sc_signature.sendinput as S

    calls = []
    monkeypatch.setattr(S.sys, "platform", "win32")
    fake = type("U", (), {"GetForegroundWindow": lambda self: 42,
                          "GetWindowThreadProcessId": lambda self, h, ref: calls.append(h) or 0})()
    monkeypatch.setattr(S, "_user32", lambda: fake)
    monkeypatch.setattr(S, "_foreground", {"hwnd": None, "result": False, "time": 0.0})
    now = [100.0]
    assert S.game_in_foreground(lambda: now[0]) is False
    now[0] = 101.0
    assert S.game_in_foreground(lambda: now[0]) is False
    assert calls == [42]                    # one look-up for the same foreground window
    now[0] = 103.0
    S.game_in_foreground(lambda: now[0])
    assert calls == [42, 42]                # and again after FOREGROUND_CACHE_S
