#!/usr/bin/env python3
"""Create deterministic test fixtures without game captures or live telemetry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def write(relative: str, value: object, *, check: bool = False) -> None:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    if check:
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"outdated synthetic fixture: {relative}")
        return
    path.write_text(content, encoding="utf-8")


def write_text(relative: str, content: str, *, check: bool = False) -> None:
    path = ROOT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if check:
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            raise SystemExit(f"outdated synthetic fixture: {relative}")
        return
    path.write_text(content, encoding="utf-8")


def main(*, check: bool = False) -> None:
    telemetry = {
        "status": "ok", "source": "synthetic", "context": "ship",
        "frames": {"vehicle": {"state": {
            "name": "Cutlass Black", "class_name": "DRAK_Cutlass_Black_100000001",
            "manufacturer_name": "Drake", "display_name": "Cutlass Black",
            "flight": {"instruments": {"speed": 123.0, "in_space": True}},
        }}},
        "age": {"vehicle": 0.0}, "events": [],
    }
    write("tests/fixtures/synthetic_telemetry.json", telemetry, check=check)
    write_text("tests/fixtures/synthetic_actionmaps.xml", """<ActionProfiles>
  <actionmap name="synthetic_ship">
    <action name="v_open_all_doors"><rebind input="kb1_mouse4"/></action>
    <action name="v_close_all_doors"><rebind input="kb1_mouse5"/></action>
    <action name="v_unlock_all_doors"><rebind input="kb1_insert"/></action>
  </actionmap>
</ActionProfiles>
""", check=check)
    telemetry_protocol = {**telemetry, "channel": {"channel": "LIVE", "version": "5.0.205.33738"}}
    telemetry_protocol["frames"] = {**telemetry["frames"],
        "header": {"game_time_unix_ms": 1795000000000},
        "game": {"state": "IN_GAME", "menu_open": False, "game_mode": "SC_Default",
                 "debug": {"fps": 59.8, "frame_time_ms": 16.7, "network": {"ping_ms": 42.0, "packet_loss_percent": 0.1},
                           "shard_name": "Stanton Simulator"}},
        "actor": {"state": {"operator_mode": "FLIGHT", "missions": [
            {"contract_id": "demo", "title": "Delivery", "status": "tracked", "revision": 2,
             "objectives_completed": 1, "objectives_total": 3, "ends_at_unix_ms": 1795002520000}]}}}
    write("shared/protocol/telemetry.json", {"type": "telemetry", "telemetry": telemetry_protocol}, check=check)
    write("shared/protocol/channels.json", {
        "type": "channels",
        "available": [
            {"channel": "auto"},
            {"channel": "LIVE", "version": "5.0.205.33738"},
            {"channel": "PTU", "version": "5.0.202.46035"},
            {"channel": "EPTU", "version": "5.0.203.46036"},
        ],
        "active": {"channel": "PTU", "version": "5.0.202.46035"},
    }, check=check)
    write("shared/protocol/set_channel.json", {"type": "set_channel", "channel": "PTU"}, check=check)
    write("shared/protocol/scan.json", {
        "type": "scan", "scan": {"value": 19200, "status": "exact", "headline": "multiple exact fits",
        "candidates": [
            {"name": "Savrilium", "count": 6, "base": 3200, "category": "ship", "exact": True},
            {"name": "Aslarite", "count": 5, "base": 3840, "category": "ship", "exact": True},
        ], "time": 0.0}, "history": [],
    }, check=check)
    from sc_signature.control import Controller

    class SyntheticConfig(dict):
        pass

    # The synthetic profile written above, never the player's own: the search would otherwise find a real
    # LIVE install on the build PC (19.12: a real LIVE install made this sample "outdated" there).
    cfg = SyntheticConfig(control={"allow": False,
                                   "actionmaps": str(ROOT / "tests" / "fixtures" / "synthetic_actionmaps.xml")})
    sender = type("Sender", (), {"supports": lambda self, keys: True, "press": lambda self, keys: None})()
    controller = Controller(cfg, sender, lambda: True)
    live = ROOT / "tests" / "fixtures" / "live-5.0.205-actions.json"
    controller.game_actions = {a["action_name"]: a["holdable"] for a in json.loads(live.read_text(encoding="utf-8"))}
    controller.operator = lambda: "TURRET"  # include the seat controls for the turret demo
    controls = controller.catalogue()
    controls["actionmaps"] = None
    write("shared/protocol/controls.json", controls, check=check)
    write("shared/protocol/command.json", {"type": "command", "action": "v_lights", "id": 7}, check=check)
    write("shared/protocol/command_result.json", {
        "type": "command_result", "action": "v_lights", "id": 7, "ok": False,
        "reason": "control from tablet is off on the PC",
    }, check=check)
    write("shared/protocol/mode.json", {
        "type": "mode", "tab": "ship", "activity": None, "context": "ship",
        "operator": "FLIGHT", "ship_class": "DRAK_Cutlass_Black_100000001",
        "route_edge": True, "time": 0.0,
    }, check=check)


if __name__ == "__main__":
    main(check="--check" in sys.argv[1:])
