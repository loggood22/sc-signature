"""Small, deterministic mining breakability model backed by SCMDB exports.

It deliberately reports an unknown input as ``None`` instead of guessing it.  The
same power-vs-decay equation is reproduced in the two mobile renderers; the JSON
vectors generated here protect the three implementations from drifting apart.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any, Iterable


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) else None


def modifier(row: dict[str, Any], name: str) -> float:
    return _number((row.get("modifiers") or {}).get(name)) or 0.0


def composition_metrics(composition: dict[str, Any], elements: dict[str, dict[str, Any]]) -> dict[str, float] | None:
    """Blend known composition parts.  Missing parts remain unknown, never zero."""
    parts: list[tuple[dict[str, Any], float]] = []
    for part in composition.get("parts") or []:
        element = elements.get(str(part.get("elementGuid")))
        lo, hi = _number(part.get("minPercent")), _number(part.get("maxPercent"))
        if element is not None and lo is not None and hi is not None:
            parts.append((element, (lo + hi) / 2.0))
    if not parts:
        return None
    # SCMDB's resistance blend: high resistance ingredients take effect first.
    resistance = 0.0
    for element, pct in sorted(parts, key=lambda item: -(_number(item[0].get("resistance")) or 0.0)):
        base = _number(element.get("resistance"))
        if base is None:
            return None
        weight = min(1.0, max(-1.0, (pct / 100.0) ** 0.6 * base))
        resistance = resistance + weight * (1.0 - resistance) if weight > 0 else resistance + weight * resistance
    instability = sum(pct / 100.0 * (_number(element.get("instability")) or 0.0) for element, pct in parts)
    yield_pct = sum(pct for _element, pct in parts)
    return {"resistancePct": resistance * 100.0, "instability": instability, "yieldPercent": yield_pct}


@dataclass(frozen=True)
class SolverInput:
    mass: float | None
    resistance_pct: float | None
    instability: float | None = None
    kind: str = "ship"


def evaluate(loadout: dict[str, Any], rock: SolverInput, globals_: dict[str, Any]) -> dict[str, Any]:
    """Return the conservative breakability calculation for one laser/module/gadget set."""
    if rock.mass is None or rock.resistance_pct is None:
        return {"possible": None, "reason": "mass or resistance: no data"}
    bucket = globals_.get({"ROC": "vehicle", "hand": "fps"}.get(rock.kind, "ship")) or {}
    decay_per_mass = _number(bucket.get("decayPerMass"))
    if decay_per_mass is None:
        return {"possible": None, "reason": "decay rate: no data"}
    resistance_factor = loadout["resistanceFactor"]
    effective = max(0.0, min(0.95, rock.resistance_pct / 100.0 * resistance_factor))
    needed = rock.mass * decay_per_mass / (1.0 - effective)
    available = loadout["power"]
    possible = available >= needed
    return {"possible": possible, "powerNeeded": round(needed, 2), "powerAvailable": round(available, 2),
            "effectiveResistancePct": round(effective * 100.0, 2),
            "marginPct": round((available / needed - 1.0) * 100.0, 2) if needed else None,
            "instability": rock.instability}


def loadouts(equipment: dict[str, Any], *, kind: str = "ship") -> Iterable[dict[str, Any]]:
    """Useful one-head configurations; modules may repeat only when slots allow it."""
    lasers = equipment.get("fpsTools", []) if kind == "hand" else equipment.get("lasers", [])
    modules = equipment.get("modules", []) if kind != "hand" else []
    gadgets = equipment.get("gadgets", []) if kind != "hand" else []
    for laser in lasers:
        power = _number((laser.get("miningBeam") or {}).get("damagePerSecond"))
        if not laser.get("name") or power is None:
            continue
        slots = int(_number(laser.get("moduleSlots")) or 0)
        module_sets = [()]
        # Full cartesian combinations are needlessly noisy; the top useful one/two-module fits cover field advice.
        for count in range(1, min(slots, 2) + 1):
            module_sets.extend(itertools.combinations_with_replacement(modules, count))
        for chosen in module_sets:
            power_factor = 1.0
            resistance_factor = 1.0 + modifier(laser, "resistance") / 100.0
            names = []
            for module in chosen:
                if not module.get("name"):
                    continue
                names.append(str(module["name"]))
                power_factor *= _number(module.get("miningDamageMultiplier")) or 1.0
                resistance_factor *= 1.0 + modifier(module, "resistance") / 100.0
            for gadget in [None, *gadgets]:
                gadget_factor = resistance_factor * (1.0 + modifier(gadget or {}, "resistance") / 100.0)
                yield {"laser": str(laser["name"]), "modules": names,
                       "gadget": gadget.get("name") if gadget else None,
                       "power": power * power_factor, "resistanceFactor": gadget_factor}


def solve(equipment: dict[str, Any], rock: SolverInput, *, limit: int = 12) -> list[dict[str, Any]]:
    """Best viable configurations first, followed by closest misses."""
    answers = []
    for loadout in loadouts(equipment, kind=rock.kind):
        result = evaluate(loadout, rock, equipment.get("globalParams") or {})
        answers.append({**loadout, **result})
    answers.sort(key=lambda row: (row.get("possible") is not True, -(row.get("marginPct") or -1e9),
                                  len(row["modules"]), bool(row["gadget"]), row["laser"]))
    return answers[:limit]


def vectors(equipment: dict[str, Any]) -> list[dict[str, Any]]:
    """Stable cross-platform vectors, intentionally independent of product naming."""
    laser = next((row for row in equipment.get("lasers", []) if _number((row.get("miningBeam") or {}).get("damagePerSecond"))), None)
    if laser is None:
        return []
    base = {"laser": laser["name"], "modules": [], "gadget": None,
            "power": _number(laser["miningBeam"].get("damagePerSecond")) or 0.0,
            "resistanceFactor": 1.0 + modifier(laser, "resistance") / 100.0}
    cases = []
    for name, mass, resistance in (("easy", 1000.0, 10.0), ("hard", 1000.0, 80.0)):
        rock = SolverInput(mass, resistance)
        result = evaluate(base, rock, equipment.get("globalParams") or {})
        cases.append({"name": name, "mass": mass, "resistancePct": resistance,
                      "power": base["power"], "resistanceFactor": base["resistanceFactor"], **result})
    return cases
