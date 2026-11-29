"""Which screen fits what the player is doing: on foot, EVA, ship, ground vehicle, turret, dead/downed.

Decided from the read-only telemetry (actor.state.locomotion / crew_role, vehicle.state.type,
recent events). A new situation must last HYSTERESIS_S before the screen follows it,
so a flickering value does not make the iPad jump; dead/downed switch at once.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Optional

HYSTERESIS_S = 0.0      # 22.11: telemetry is exact and instant - follow it at once (gaps still wait)
UNKNOWN_HOLD_S = 5.0     # a gap in the stream does not throw the screen away at once
LIFE_EVENTS = ("ACTOR_DEAD", "ACTOR_DOWNED", "ACTOR_SPAWN", "ACTOR_RESPAWN")
CONTEXTS = ("unknown", "on_foot", "eva", "ship", "vehicle", "turret", "seated", "downed", "dead")


def raw_context(frames: Dict[str, Any], age: Dict[str, float], events) -> str:
    # 1. the most recent life event wins while it is fresh
    life = [e for e in (events or []) if e.get("type") in LIFE_EVENTS]
    if life:
        last = min(life, key=lambda e: e.get("ago", 1e9))
        if last["type"] == "ACTOR_DEAD" and last.get("ago", 1e9) < 120:
            return "dead"
        if last["type"] == "ACTOR_DOWNED" and last.get("ago", 1e9) < 300:
            return "downed"
    actor = (frames.get("actor") or {}).get("state") or {}
    vehicle = (frames.get("vehicle") or {}).get("state") or {}
    vehicle_fresh = bool(vehicle) and age.get("vehicle", 1e9) < 3.0
    vtype = vehicle.get("type") if vehicle_fresh else None
    loco = actor.get("locomotion")
    role = actor.get("crew_role")
    if loco == "ON_FOOT":
        return "on_foot"
    if loco == "EVA":
        return "eva"
    if loco == "SEATED" or (not loco and vehicle_fresh):
        if role == "GUNNER":
            return "turret"
        if vtype in ("GROUND", "GRAVLEV", "BOAT"):
            return "vehicle"
        if vtype == "SPACESHIP" or vehicle_fresh:
            return "ship"
        return "seated"
    return "unknown"


class ContextTracker:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.stable = "unknown"
        self._pending: Optional[str] = None
        self._since = 0.0

    def update(self, frames, age, events) -> str:
        raw = raw_context(frames, age, events)
        now = self.clock()
        if raw == self.stable:
            self._pending = None
        elif raw in ("dead", "downed"):
            self.stable, self._pending = raw, None
        elif raw != self._pending:
            self._pending, self._since = raw, now
        elif now - self._since >= (UNKNOWN_HOLD_S if raw == "unknown" else HYSTERESIS_S):
            self.stable, self._pending = raw, None
        return self.stable
