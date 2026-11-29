"""Which screen: on foot / EVA / ship / vehicle / turret / downed / dead, with hysteresis."""
import json
from pathlib import Path

from sc_signature.context import ContextTracker, raw_context

LIVE = json.loads((Path(__file__).parent / "fixtures" / "synthetic_telemetry.json").read_text())["frames"]
FRESH = {"vehicle": 0.1, "actor": 0.1}


def frames(loco=None, role=None, vtype=None):
    f = {}
    if loco or role:
        f["actor"] = {"state": {k: v for k, v in (("locomotion", loco), ("crew_role", role)) if v}}
    if vtype:
        f["vehicle"] = {"state": {"type": vtype}}
    return f


def test_live_frame_is_ship():
    assert raw_context(LIVE, FRESH, []) == "ship"     # SEATED + PILOT in a SPACESHIP (Gatac Hyun)


def test_rules():
    assert raw_context(frames("ON_FOOT"), FRESH, []) == "on_foot"
    assert raw_context(frames("EVA"), FRESH, []) == "eva"
    assert raw_context(frames("SEATED", "GUNNER", "SPACESHIP"), FRESH, []) == "turret"
    assert raw_context(frames("SEATED", "PILOT", "GROUND"), FRESH, []) == "vehicle"
    assert raw_context(frames("SEATED", "PILOT", "GRAVLEV"), FRESH, []) == "vehicle"
    assert raw_context(frames("SEATED", "PILOT", "SPACESHIP"), {"vehicle": 9.0}, []) == "seated"  # stale vehicle
    assert raw_context({}, {}, []) == "unknown"
    assert raw_context(frames("ON_FOOT"), FRESH, [{"type": "ACTOR_DEAD", "ago": 3}]) == "dead"
    assert raw_context(frames("ON_FOOT"), FRESH, [{"type": "ACTOR_DEAD", "ago": 30},
                                                   {"type": "ACTOR_RESPAWN", "ago": 2}]) == "on_foot"
    assert raw_context(frames("ON_FOOT"), FRESH, [{"type": "ACTOR_DOWNED", "ago": 1}]) == "downed"


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_hysteresis_and_flicker():
    clk = Clock()
    tr = ContextTracker(clock=clk)
    ship, foot = frames("SEATED", "PILOT", "SPACESHIP"), frames("ON_FOOT")
    assert tr.update(ship, FRESH, []) == "unknown"
    clk.t = 1.1
    assert tr.update(ship, FRESH, []) == "ship"
    # a 0.5 s blip of ON_FOOT does not move the screen
    clk.t = 2.0
    assert tr.update(foot, FRESH, []) == "ship"
    clk.t = 2.5
    assert tr.update(ship, FRESH, []) == "ship"
    # a real change does, after 1 s
    clk.t = 3.0
    assert tr.update(foot, FRESH, []) == "ship"
    clk.t = 4.1
    assert tr.update(foot, FRESH, []) == "on_foot"
    # death switches at once
    clk.t = 4.2
    assert tr.update(foot, FRESH, [{"type": "ACTOR_DEAD", "ago": 0.1}]) == "dead"
    # a gap in the stream is held for 5 s, not dropped to "unknown"
    clk.t = 10
    tr2 = ContextTracker(clock=clk)
    tr2.stable = "ship"
    assert tr2.update({}, {}, []) == "ship"
    clk.t = 13
    assert tr2.update({}, {}, []) == "ship"
    clk.t = 15.1
    assert tr2.update({}, {}, []) == "unknown"
