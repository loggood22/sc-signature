"""Read-only helpers for the generated SCMDB blueprint index (schema 2).

Every relationship — blueprint -> missions, ingredient -> ore -> places, "what else of this blueprint
is at this place" — is joined once in ``tools/update_scmdb.py``.  This module only looks things up
and formats them; Android (BlueprintIndex.kt) and iOS (BlueprintIndex.swift) do exactly the same,
and the three test suites hold the same expectations.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any

SCHEMA = 2
ALL = "All"


def load_index(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not isinstance(data.get("blueprints"), list):
        raise ValueError("unsupported SCMDB blueprint index")
    for row in data["blueprints"]:
        row["qualitySlots"] = data.get("qualityProfiles", {}).get(row.get("qualityKey"), [])
    data["_pages"] = {page["id"]: page for page in data.get("locationPages", [])}
    return data


def categories(index: dict[str, Any]) -> tuple[str, ...]:
    """Filter chips: "All" first, then categories by how many blueprints they hold."""
    counts: dict[str, int] = {}
    for row in index["blueprints"]:
        counts[row.get("category") or "Other"] = counts.get(row.get("category") or "Other", 0) + 1
    return (ALL, *sorted(counts, key=lambda name: (-counts[name], name.casefold())))


def search(index: dict[str, Any], query: str = "", category: str = ALL) -> list[dict[str, Any]]:
    """Every word must appear in the name, manufacturer, category or an ingredient."""
    words = query.casefold().split()
    result = []
    for row in index["blueprints"]:
        if category not in (ALL, "") and row.get("category") != category:
            continue
        haystack = " ".join([row.get("name", ""), row.get("manufacturer", ""), row.get("category", ""),
                             row.get("subtypeLabel", ""), *(m["name"] for m in row.get("materials", []))]).casefold()
        if all(word in haystack for word in words):
            result.append(row)
    return result


def blueprint(index: dict[str, Any], blueprint_id: str) -> dict[str, Any] | None:
    return next((row for row in index["blueprints"] if row["id"] == blueprint_id), None)


def ore(index: dict[str, Any], name: str) -> dict[str, Any] | None:
    return index.get("ores", {}).get(name)


def places(index: dict[str, Any], name: str) -> list[dict[str, Any]]:
    """Places of one ore, already ordered by best yield in the index."""
    return list((ore(index, name) or {}).get("places", []))


def also_here(index: dict[str, Any], row: dict[str, Any], ore_name: str, location_id: str) -> list[str]:
    """Other ingredients of this blueprint that are found at the same place."""
    key = row.get("routeKey")
    return list(index.get("routes", {}).get(key, {}).get(ore_name, {}).get(location_id, [])) if key else []


def location_page(index: dict[str, Any], location_id: str) -> dict[str, Any] | None:
    pages = index.get("_pages")
    if pages is None:
        return next((p for p in index.get("locationPages", []) if p.get("id") == location_id), None)
    return pages.get(location_id)


def coverage(index: dict[str, Any]) -> dict[str, int]:
    return dict(index.get("coverage", {}))


# --- formatting: the same words and numbers on PC, Android and iOS --------------------------------

def number(value: float | int | None) -> str:
    """0.64 -> "0.64", 4.0 -> "4", 44.0 -> "44", 9.7 -> "9.7"; never more than three decimals."""
    if value is None:
        return ""
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def quantity(material: dict[str, Any]) -> str:
    """Ingredient amount with its unit: "0.64 SCU" for resources, "4 pcs" for item ingredients."""
    if material.get("quantity") is None:
        return ""
    return f"{number(material['quantity'])} {material.get('unit') or 'SCU'}"


def percent_range(low: float | None, high: float | None) -> str:
    if low is None or high is None:
        return ""
    return f"{number(low)}%" if low == high else f"{number(low)}–{number(high)}%"


def signed_percent(fraction: float | None) -> str:
    """SCMDB stores element resistance as a fraction: 0.95 -> "+95%", -0.4 -> "−40%"."""
    if fraction is None:
        return ""
    value = round(fraction * 100)
    return "0%" if value == 0 else f"{'+' if value > 0 else '−'}{abs(value)}%"


def method_label(method: str) -> str:
    return {"ship": "Ship", "ROC": "ROC", "hand": "Hand"}.get(method, method)


def place_title(place: dict[str, Any]) -> str:
    return " · ".join(str(part) for part in (place.get("system"), place.get("location")) if part)


def mission_line(mission: dict[str, Any], rep: str = "rep {n}", chance: str = "{pct}% chance") -> str:
    """'Jr. Contractor · rep 800 · Pyro, Stanton · 50% chance' — empty parts are left out."""
    parts = []
    if mission.get("rank"):
        parts.append(str(mission["rank"]))
    if mission.get("minimumReputation"):  # 0 is the entry rank: nothing to earn
        parts.append(rep.format(n=number(mission["minimumReputation"])))
    if mission.get("systems"):
        parts.append(", ".join(mission["systems"]))
    odds = mission.get("chance")
    if isinstance(odds, (int, float)) and 0 < odds < 1:
        parts.append(chance.format(pct=number(odds * 100)))
    return " · ".join(parts)


# Reference and materials use the existing generated ore/location index, never a second atlas.
def material_names(index: dict[str, Any], query: str = "") -> list[str]:
    words = query.casefold().split()
    return sorted((n for n in {m["name"] for b in index["blueprints"] for m in b["materials"]}
                   if all(w in n.casefold() for w in words)), key=str.casefold)


def uses(index: dict[str, Any], name: str) -> list[dict[str, Any]]:
    return [b for b in index["blueprints"] if any(m["name"] == name for m in b["materials"])]


def ore_name(index: dict[str, Any], name: str) -> str | None:
    key = name.split(" (")[0].strip().casefold()
    return next((n for n in index["ores"] if n.casefold() == key), None)


def reference_places(index: dict[str, Any], query: str = "", method: str = ALL) -> list[dict[str, Any]]:
    words = query.casefold().split()
    result = []
    for page in index.get("locationPages", []):
        ores = [o for o in page["ores"] if any(method == ALL or r["method"] == method for r in o["rocks"])]
        haystack = " ".join([place_title(page), *(o["name"] for o in ores)]).casefold()
        if ores and all(w in haystack for w in words):
            result.append(page)
    return sorted(result, key=lambda p: place_title(p).casefold())


def reference_ores(index: dict[str, Any], query: str = "", method: str = ALL) -> list[dict[str, Any]]:
    words = query.casefold().split()
    result = []
    for name, row in index["ores"].items():
        places = [p for p in row["places"] if method == ALL or method in p["methods"]]
        haystack = " ".join([name, *(place_title(p) for p in places)]).casefold()
        if places and all(w in haystack for w in words):
            result.append(row)
    return sorted(result, key=lambda o: o["name"].casefold())


def slot_effects(slot: dict[str, Any], quality: int) -> dict[str, tuple[str, float, bool]]:
    q = max(slot["minimumQuality"], min(1000, max(0, quality)))
    grouped: dict[str, list] = {}
    for m in slot["modifiers"]:
        if m.get("propertyKey"):
            grouped.setdefault(m["propertyKey"], []).append(m)
    out = {}
    for key, rows in grouped.items():
        rows.sort(key=lambda r: r.get("startQuality", 0))
        m = next((r for r in rows if r.get("startQuality", 0) <= q <= r.get("endQuality", 1000)),
                 rows[0] if q < rows[0].get("startQuality", 0) else rows[-1])
        start, end = m.get("startQuality", 0), m.get("endQuality", 1000)
        f = max(0, min(1, (q - start) / (end - start))) if end > start else 0
        value = m.get("modifierAtStart", 1) + f * (m.get("modifierAtEnd", 1) - m.get("modifierAtStart", 1))
        out[key] = (m.get("propertyName") or key, value, m.get("additive", False))
    return out


def quality_effects(row: dict[str, Any], qualities: list[int]) -> list[tuple[str, float, bool]]:
    out: dict[str, tuple[str, float, bool]] = {}
    for i, slot in enumerate(row.get("qualitySlots", [])):
        for key, (name, value, additive) in slot_effects(slot, qualities[i] if i < len(qualities) else 500).items():
            previous = out.get(key, (name, 0 if additive else 1, additive))[1]
            out[key] = (name, previous + value - (0 if additive else 1), additive)
    return sorted(((n, float(math.floor(v + 0.5)) if a else v, a) for n, v, a in out.values()), key=lambda r: r[0].casefold())


def effect_text(value: float, additive: bool) -> str:
    if additive:
        return f"{value:+.0f} pips"
    return f"×{value:.3f} · {(value - 1) * 100:+.2f}%"


# Filters always test a single rock: chance from one rock cannot satisfy content from another.
RARITY_ORDER = {name: i for i, name in enumerate(('common', 'uncommon', 'rare', 'epic', 'legendary'))}


def data_channel(value: str | None) -> str:
    return 'ptu' if (value or '').upper() in ('PTU', 'EPTU', 'TECH-PREVIEW') else 'live'


@dataclass
class OreFilters:
    system: str = ALL
    location_type: str = ALL
    method: str = ALL
    rarity: str = ALL
    chance: float = 0
    content: float = 0
    refinery: bool = False
    sort: str = 'name'

    def rocks(self, row: dict) -> list[dict]:
        if self.rarity != ALL and row.get('rarity') != self.rarity:
            return []
        return [r for r in row['rocks'] if (self.method == ALL or r['method'] == self.method)
                and (self.chance == 0 or r.get('share', -1) >= self.chance)
                and (self.content == 0 or r.get('min', -1) >= self.content)]

    def page(self, page: dict) -> bool:
        return ((self.system == ALL or page.get('system') == self.system)
                and (self.location_type == ALL or page.get('locationType') == self.location_type)
                and (not self.refinery or bool(page.get('refineries'))))


def _rank(name: str, rocks: list[dict], rarity: str | None, count: int, sort: str):
    metric = {'chance': max((r.get('share', 0) for r in rocks), default=0),
              'content': max((r.get('min', 0) for r in rocks), default=0),
              'rarity': RARITY_ORDER.get(rarity, -1), 'places': count}.get(sort, 0)
    return (-metric, name.casefold())


def filtered_pages(index: dict, query: str = '', filters: OreFilters | None = None) -> list[dict]:
    f = filters or OreFilters()
    result = []
    for page in index.get('locationPages', []):
        if not f.page(page): continue
        ores = [{**o, 'rocks': f.rocks(o)} for o in page['ores'] if f.rocks(o)]
        if not ores or not all(w in (' '.join([place_title(page), *(o['name'] for o in ores)])).casefold() for w in query.casefold().split()): continue
        ores.sort(key=lambda o: _rank(o['name'], o['rocks'], o.get('rarity'), len(index['ores'][o['name']]['places']), f.sort))
        result.append({**page, 'ores': ores})
    return sorted(result, key=lambda p: _rank(place_title(p), [r for o in p['ores'] for r in o['rocks']],
                  max((o.get('rarity') for o in p['ores']), key=lambda v: RARITY_ORDER.get(v, -1)), len(p['ores']), f.sort))


def filtered_ores(index: dict, query: str = '', filters: OreFilters | None = None) -> list[dict]:
    f = filters or OreFilters()
    pages = filtered_pages(index, filters=f)
    result = []
    for name, ore in index['ores'].items():
        matched = [p for p in pages if any(o['name'] == name for o in p['ores'])]
        if not matched or not all(w in (' '.join([name, *(place_title(p) for p in matched)])).casefold() for w in query.casefold().split()): continue
        rocks = [r for p in matched for o in p['ores'] if o['name'] == name for r in o['rocks']]
        ids = {p['id'] for p in matched}
        result.append({**ore, 'places': sorted([p for p in ore['places'] if p['locationId'] in ids],
                      key=lambda p: _rank(place_title(p), next(o['rocks'] for pg in matched if pg['id'] == p['locationId'] for o in pg['ores'] if o['name'] == name), ore.get('rarity'), len(matched), f.sort)), '_rocks': rocks})
    return sorted(result, key=lambda o: _rank(o['name'], o['_rocks'], o.get('rarity'), len(o['places']), f.sort))
