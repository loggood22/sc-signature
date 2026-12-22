"""Create the small, attributed SCMDB data set used by future SC Signature features.

The command is deliberately reproducible: without ``--source-dir`` it clones the
public mirror, checks out :data:`PINNED_COMMIT`, and reads only the files named by
``data/latest.json``.  Tests use ``--source-dir`` with their saved miniature
snapshot, so they never need the network.

Examples:
    python tools/update_scmdb.py --channel all --live-game 5.0     # the release update: both channels, one command
    python tools/update_scmdb.py
    python tools/update_scmdb.py --source-dir tests/fixtures/scmdb --output /tmp/scmdb
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parent.parent
# Direct ``python tools/update_scmdb.py`` has tools/ on sys.path, not the project root.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from sc_signature.mining_solver import vectors as solver_vectors
MIRROR_URL = "https://github.com/KrovaxCode/SCMDB_DATA.git"
# Do not replace this with a branch name: reviews must be able to reproduce an
# update even after the mirror advances.
PINNED_COMMIT = "6b826f33e36c65ed7a3f1a2cc22d4e8ae176b97b"   # sync 2026-12-19T09:02:53Z: live 5.0.0-live.13468618 (no ptu set)
SOURCE_URL = "https://github.com/KrovaxCode/SCMDB_DATA"
SCMDB_URL = "https://scmdb.net/"


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"SCMDB input is missing: {path.name}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(f"SCMDB input is not JSON: {path.name}: {exc}") from exc


def require_mapping(value: Any, description: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be an object")
    return value


def require_list(value: Any, description: str) -> list[Any]:
    if not isinstance(value, list):
        raise ValueError(f"{description} must be an array")
    return value


def stable_write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pick_fields(row: dict[str, Any], fields: Iterable[str]) -> dict[str, Any]:
    return {field: row[field] for field in fields if field in row and row[field] is not None}


def source_files(source: Path, channel: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    latest = require_mapping(read_json(source / "data" / "latest.json"), "latest.json")
    channels = require_mapping(latest.get("channels"), "latest.json channels")
    selected = require_mapping(channels.get(channel), f"latest.json channel {channel!r}")
    version = selected.get("version")
    files = require_mapping(selected.get("files"), f"latest.json channel {channel!r} files")
    if not isinstance(version, str) or not version:
        raise ValueError(f"latest.json channel {channel!r} has no version")
    mining_name = files.get("mining_data")
    equipment_name = files.get("mining_equipment")
    crafting_name = files.get("crafting_blueprints")
    merged_name = files.get("merged")
    names = (mining_name, equipment_name, crafting_name, merged_name)
    if not all(isinstance(name, str) and Path(name).name == name for name in names):
        raise ValueError("latest.json names unsafe SCMDB input files")
    mining = require_mapping(read_json(source / "data" / mining_name), str(mining_name))
    equipment = require_mapping(read_json(source / "data" / equipment_name), str(equipment_name))
    crafting = require_mapping(read_json(source / "data" / crafting_name), str(crafting_name))
    merged = require_mapping(read_json(source / "data" / merged_name), str(merged_name))
    if any(data.get("version") != version for data in (mining, equipment, crafting, merged)):
        raise ValueError("SCMDB input files do not match latest.json version")
    return selected, mining, equipment, crafting, merged


INDEX_SCHEMA = 2

# SCMDB location groups that hold mineable rocks, and the way each is mined.
MINING_METHODS = {"SpaceShip_Mineables": "ship", "SpaceShip_Mineables_Rare": "ship",
                  "GroundVehicle_Mineables": "ROC", "FPS_Mineables": "hand"}
METHOD_ORDER = {"ship": 0, "ROC": 1, "hand": 2}
# The scanner value that belongs to each way of mining (SCMDB element fields).
METHOD_SIGNATURE = {"ship": "scanSignature", "ROC": "groundScanSignature", "hand": "fpsScanSignature"}

# Blueprint categories as the player says them; the raw gear/type stay in the record too.
TYPE_LABELS = {
    "armour": "Armour", "ammo": "Ammo", "attachments": "Attachment", "powerplant": "Power plant",
    "cooler": "Cooler", "shield": "Shield", "quantumdrive": "Quantum drive", "radar": "Radar",
    "mininglaser": "Mining laser", "miningmodule": "Mining module", "tractorbeam": "Tractor beam",
    "refuelling": "Refuelling", "salvage": "Salvage", "orepod": "Ore pod",
}


def category_label(gear: Any, item_type: Any) -> str:
    if item_type == "weapons":
        return "Ship weapon" if gear == "vehiclegear" else "Personal weapon"
    if gear == "missionitems":
        return "Mission item"
    if isinstance(item_type, str) and item_type:
        return TYPE_LABELS.get(item_type, item_type.replace("_", " ").capitalize())
    return "Other"


def subtype_label(value: Any) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    if value.startswith("size") and value[4:].isdigit():
        return f"Size {value[4:]}"
    return {"lmg": "LMG", "smg": "SMG"}.get(value, value.replace("_", " ").capitalize())


def display_ore(value: str) -> str:
    """Use one spelling for resource names and mining element names."""
    return value.replace(" (Ore)", "").replace(" (Raw)", "").strip()


def _round(value: float) -> float:
    return round(value + 0.0, 1)


def element_names(mining: dict[str, Any]) -> dict[str, str]:
    """SCMDB element id -> the name a blueprint uses for the same material ("Ice (Raw)" -> "Pressurized Ice")."""
    return {row["id"]: display_ore(str(row.get("materialName") or row["name"])) for row in element_rows(mining)}


def rock_content(composition: dict[str, Any], names: dict[str, str]) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """What one rock type holds, per ore.

    A rock type is named after its main ore and carries other ores as smaller admixtures: "Raw Silicon"
    rock holds Silicon and Hephaestanite.  SCMDB lists one ore in several parts; every part is present
    in the same rock at once, so the ore's share is the sum of its parts (SCMDB changelog 1.0.6:
    "element concentration percentages now correctly sum NQ + HQ parts (both tiers are present
    simultaneously)").  When one part has a higher quality scale it is the small high-quality share
    (SCMDB 0.9.21: "small amounts available in high quality"); it is kept as ``hqMin``/``hqMax``.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    primary = None
    for part in composition.get("parts") or []:
        ore = names.get(str(part.get("elementGuid"))) or (display_ore(str(part["elementName"])) if part.get("elementName") else None)
        lo, hi = part.get("minPercent"), part.get("maxPercent")
        if not ore or not isinstance(lo, (int, float)) or not isinstance(hi, (int, float)):
            continue
        primary = primary or ore
        grouped.setdefault(ore, []).append(part)
    content = {}
    for ore, parts in grouped.items():
        row = {"min": _round(sum(p["minPercent"] for p in parts)), "max": _round(sum(p["maxPercent"] for p in parts))}
        scales = [p.get("qualityScale") for p in parts]
        if len(parts) > 1 and all(isinstance(s, (int, float)) for s in scales) and len(set(scales)) > 1:
            best = max(parts, key=lambda p: p["qualityScale"])
            if sum(1 for s in scales if s == best["qualityScale"]) == 1:
                row.update(hqMin=_round(best["minPercent"]), hqMax=_round(best["maxPercent"]))
        content[ore] = row
    return primary, content


def location_rocks(location: dict[str, Any], compositions: dict[str, dict[str, Any]],
                   names: dict[str, str]) -> list[dict[str, Any]]:
    """Rock types at one location: way of mining, share of that way's rocks, ores inside.

    ``share`` = percent of the rocks met with this way of mining here that are this rock type:
    group weight x the deposit's relative probability within its group (SCMDB 1.0.6 "absolute
    location spawn probability").  Rocks of one type from different SCMDB presets are merged, as
    SCMDB does (0.9.6 "Duplicate deposit entries merged (same rock type, different compositions)").
    """
    groups = [g for g in location["groups"] if g.get("groupName") in MINING_METHODS]
    weight_by_method: dict[str, float] = {}
    for group in groups:
        method = MINING_METHODS[group["groupName"]]
        weight_by_method[method] = weight_by_method.get(method, 0.0) + float(group.get("groupProbability") or 0.0)
    rocks: dict[tuple[str, str, str], dict[str, Any]] = {}
    for group in groups:
        method = MINING_METHODS[group["groupName"]]
        total = sum(float(d.get("relativeProbability") or 0.0) for d in group["deposits"])
        method_weight = weight_by_method.get(method) or 0.0
        for deposit in group["deposits"]:
            composition = compositions.get(str(deposit.get("compositionGuid")))
            if not composition:
                continue
            primary, content = rock_content(composition, names)
            if not primary:
                continue
            share = None
            if total > 0 and method_weight > 0:
                share = 100.0 * float(group.get("groupProbability") or 0.0) / method_weight * \
                    float(deposit.get("relativeProbability") or 0.0) / total
            rock = rocks.setdefault((method, primary, group["groupName"]), {"rock": primary, "method": method, "group": group["groupName"], "rareGroup": group["groupName"] == "SpaceShip_Mineables_Rare", "share": 0.0, "ores": {}})
            rock["share"] = None if share is None or rock["share"] is None else rock["share"] + share
            for ore, values in content.items():
                known = rock["ores"].get(ore)
                if known is None:
                    rock["ores"][ore] = dict(values)
                else:  # two presets of one rock type: the widest range covers both
                    known["min"], known["max"] = min(known["min"], values["min"]), max(known["max"], values["max"])
    result = []
    for rock in rocks.values():
        if rock["share"] is not None:
            rock["share"] = _round(rock["share"])
        else:
            del rock["share"]
        result.append(rock)
    return sorted(result, key=lambda r: (METHOD_ORDER[r["method"]], -(r.get("share") or 0.0), r["rock"].casefold()))


def ore_facts(element: dict[str, Any], methods: Iterable[str]) -> dict[str, Any]:
    """Per-ore facts shown on every page; absent SCMDB values are left out, never invented."""
    facts = pick_fields(element, ("rarity", "instability", "resistance", "qualityBands"))
    signatures = {}
    for method in methods:
        value = element.get(METHOD_SIGNATURE[method])
        if isinstance(value, (int, float)):
            signatures[method] = value
    if signatures:
        facts["signatures"] = signatures
    return facts


def mining_index(mining: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Location pages and the ore -> places table, joined once for every client.

    Places of an ore are ordered by the best yield: the highest share of that ore a single rock can
    hold there, then how many of the rocks met there carry it, then by name.
    """
    names = element_names(mining)
    elements_by_name: dict[str, dict[str, Any]] = {}
    for row in element_rows(mining):
        elements_by_name.setdefault(names[row["id"]], row)
    compositions = {row["id"]: row for row in composition_rows(mining)}
    refinery_alias = {display_ore(name): name for name in names.values()}
    for row in composition_rows(mining):  # refinery profiles name some ores by rock: "Raw Silicon", "Raw Ice"
        primary, _content = rock_content(row, names)
        if primary:
            refinery_alias.setdefault(display_ore(row["name"]), primary)
    refineries = require_list(mining.get("refineries") or [], "mining refineries")
    profiles = require_mapping(mining.get("refineryProfiles") or {}, "mining refineryProfiles")
    pages: list[dict[str, Any]] = []
    ores: dict[str, dict[str, Any]] = {}
    for location in location_rows(mining, salvage=False):
        rocks = location_rocks(location, compositions, names)
        if not rocks:
            continue
        system, place = location.get("system"), location.get("locationName")
        page_id = location_id(system, place)
        page_ores: dict[str, dict[str, Any]] = {}
        for rock in rocks:
            for ore, values in rock["ores"].items():
                entry = page_ores.setdefault(ore, {"name": ore, "rocks": []})
                entry["rocks"].append({"rock": rock["rock"], "method": rock["method"], "group": rock["group"], "rareGroup": rock["rareGroup"], **values,
                                       **({"share": rock["share"]} if "share" in rock else {})})
        listed = []
        for ore, entry in page_ores.items():
            entry["rocks"].sort(key=lambda r: (-r["max"], -(r.get("share") or 0.0), METHOD_ORDER[r["method"]]))
            methods = sorted({r["method"] for r in entry["rocks"]}, key=METHOD_ORDER.get)
            best = entry["rocks"][0]
            facts = ore_facts(elements_by_name.get(ore, {}), methods)
            listed.append({"name": ore, "methods": methods, "bestMax": best["max"], **facts, "rocks": entry["rocks"]})
            # the row an ore page shows for this place: the richest rock and how many of the rocks met
            # there (with that way of mining) are that rock
            share = best.get("share")
            ore_row = ores.setdefault(ore, {"name": ore, **ore_facts(elements_by_name.get(ore, {}), ()), "places": []})
            ore_row.setdefault("signatures", {}).update(facts.get("signatures", {}))
            ore_row["places"].append({"locationId": page_id, "system": system, "location": place,
                                      **pick_fields(location, ("locationType",)), "methods": methods,
                                      "bestMin": best["min"], "bestMax": best["max"], "bestRock": best["rock"],
                                      "bestMethod": best["method"],
                                      **({"hqMin": best["hqMin"], "hqMax": best["hqMax"]} if "hqMin" in best else {}),
                                      **({"rockShare": share} if share is not None else {})})
        # ship ores first, then ROC, then hand-mined; the richest first within each
        listed.sort(key=lambda r: (METHOD_ORDER[r["rocks"][0]["method"]], -r["bestMax"], r["name"].casefold()))
        nearby = []
        for refinery in refineries:
            if refinery.get("system") != system or not refinery.get("name"):
                continue
            profile = profiles.get(refinery.get("profileId"), {})
            bonuses = {}
            for key, value in profile.items():
                ore = refinery_alias.get(display_ore(str(key)))
                if ore and isinstance(value, (int, float)):
                    bonuses[ore] = value
            nearby.append({"name": refinery["name"], "bonuses": dict(sorted(bonuses.items()))})
        pages.append({"id": page_id, "system": system, "location": place,
                      **pick_fields(location, ("locationType",)), "ores": listed,
                      "refineries": sorted(nearby, key=lambda r: str(r["name"]).casefold())})
    for row in ores.values():
        if not row.get("signatures"):
            row.pop("signatures", None)
        row["places"].sort(key=lambda p: (-p["bestMax"], -(p.get("rockShare") or 0.0),
                                          str(p.get("system") or "").casefold(), str(p.get("location") or "").casefold()))
    return pages, dict(sorted(ores.items(), key=lambda item: item[0].casefold()))


def blueprint_rows(crafting: dict[str, Any]) -> list[dict[str, Any]]:
    """Ingredients of the first tier.  Resource quantities are SCU (SCMDB shows "0.5 SCU" for the same
    field, changelog 1.0.20); item ingredients (hand/ROC gems such as Hadanite) are whole pieces."""
    rows = []
    for value in require_list(crafting.get("blueprints"), "crafting blueprints"):
        bp = require_mapping(value, "crafting blueprint")
        guid, name = bp.get("guid"), bp.get("productName")
        if not isinstance(guid, str) or not isinstance(name, str):
            continue
        tiers = require_list(bp.get("tiers"), f"blueprint {guid} tiers")
        materials = []
        craft_time = None
        quality_slots = []
        for tier in tiers[:1]:
            tier = require_mapping(tier, f"blueprint {guid} tier")
            craft_time = tier.get("craftTimeSeconds")
            for slot in require_list(tier.get("slots"), f"blueprint {guid} slots"):
                slot = require_mapping(slot, f"blueprint {guid} slot")
                options = require_list(slot.get("options"), f"blueprint {guid} slot options")
                primary = options[0] if options else {}
                modifiers = (primary.get("modifiers") or []) + (slot.get("modifiers") or [])
                quality_slots.append({"name": slot.get("name") or "", "minimumQuality":
                    max(0, min(1000, int(primary.get("minQuality") or 0))),
                    "modifiers": [pick_fields(m, ("propertyKey", "propertyName", "startQuality", "endQuality",
                        "modifierAtStart", "modifierAtEnd", "additive")) for m in modifiers]})
                for number, option in enumerate(options):
                    option = require_mapping(option, f"blueprint {guid} option")
                    kind = option.get("type")
                    raw = option.get("resourceName") if kind == "resource" else option.get("itemName") if kind == "item" else None
                    if not isinstance(raw, str) or not raw:
                        continue
                    material = {"name": display_ore(raw), "unit": "SCU" if kind == "resource" else "pcs"}
                    if isinstance(option.get("quantity"), (int, float)):
                        material["quantity"] = option["quantity"]
                    if isinstance(option.get("minQuality"), (int, float)) and option["minQuality"] > 0:
                        material["minQuality"] = option["minQuality"]
                    if isinstance(slot.get("name"), str) and slot["name"]:
                        material["slot"] = slot["name"]
                    if number:  # a second option of one slot is an alternative, not an extra ingredient
                        material["alternative"] = True
                    materials.append(material)
        row = {"id": guid, "name": name, **pick_fields(bp, ("gear", "type", "subtype", "manufacturer")),
               "category": category_label(bp.get("gear"), bp.get("type")), "materials": materials,
               "qualitySlots": quality_slots}
        if subtype_label(bp.get("subtype")):
            row["subtypeLabel"] = subtype_label(bp.get("subtype"))
        if isinstance(craft_time, (int, float)):
            row["craftTimeSeconds"] = craft_time
        rows.append(row)
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["id"]))


def contract_index(merged):
    """Resolve pools to the same record IDs used for direct blueprint navigation."""
    pools = require_mapping(merged.get("blueprintPools"), "merged blueprintPools")
    rows = []
    for contract in require_list(merged.get("contracts"), "merged contracts"):
        row = pick_fields(contract, ("id", "title", "contractorName", "rewardUEC", "blueprintRewards",
                                     "systems", "missionType"))
        if not row.get("id") and not (row.get("title") and row.get("contractorName")):
            continue
        cards = {}
        for reward in row.get("blueprintRewards") or []:
            if not isinstance(reward, dict):
                continue
            for item in pools.get(reward.get("blueprintPool"), {}).get("blueprints", []):
                if isinstance(item, dict) and isinstance(item.get("blueprintRecord"), str):
                    record = item["blueprintRecord"]
                    cards[record] = {"id": record, "name": item.get("name") or record}
        if cards:
            row["blueprints"] = list(cards.values())
        rows.append(row)
    return rows


def mission_rewards(merged: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Contract -> reward pool -> blueprint, resolved once and grouped by who hands the contract out.

    The same contract offered in several systems is one row with all its systems.
    """
    pools = require_mapping(merged.get("blueprintPools"), "merged blueprintPools")
    pool_blueprints = {pool_id: require_mapping(value, "blueprint pool").get("blueprints", [])
                       for pool_id, value in pools.items()}
    found: dict[str, dict[tuple[Any, ...], dict[str, Any]]] = {}
    for contract in require_list(merged.get("contracts"), "merged contracts"):
        contract = require_mapping(contract, "contract")
        rewards = contract.get("blueprintRewards") or []
        if not isinstance(rewards, list):
            continue
        standing = contract.get("minStanding") or {}
        name = contract.get("title") or contract.get("debugName")
        giver = contract.get("contractorName") or "Unknown contractor"
        systems = [s for s in contract.get("systems") or [] if isinstance(s, str)]
        for reward in rewards:
            if not isinstance(reward, dict):
                continue
            for entry in pool_blueprints.get(reward.get("blueprintPool"), []):
                if not isinstance(entry, dict) or not isinstance(entry.get("blueprintRecord"), str):
                    continue
                key = (giver, name, standing.get("name"), standing.get("minReputation"), reward.get("chance"))
                mission = found.setdefault(entry["blueprintRecord"], {}).setdefault(key, {
                    "giver": giver, "name": name, "rank": standing.get("name"),
                    "minimumReputation": standing.get("minReputation"), "chance": reward.get("chance"), "systems": []})
                for system in systems:
                    if system not in mission["systems"]:
                        mission["systems"].append(system)
    result: dict[str, list[dict[str, Any]]] = {}
    for record, missions in found.items():
        groups: dict[str, list[dict[str, Any]]] = {}
        for mission in missions.values():
            row = {k: v for k, v in mission.items() if v is not None and v != [] and k != "giver"}
            row["systems"] = sorted(mission["systems"])
            groups.setdefault(mission["giver"], []).append(row)
        result[record] = [{"giver": giver, "missions": sorted(rows, key=lambda m: (
            m.get("minimumReputation") or 0, str(m.get("name") or "").casefold()))}
            for giver, rows in sorted(groups.items(), key=lambda item: item[0].casefold())]
    return result


def location_id(system: Any, location: Any) -> str:
    """Portable identifier; source names are stable SCMDB display names."""
    return f"{system or '—'}::{location or '—'}"


def blueprint_index(crafting: dict[str, Any], mining: dict[str, Any], merged: dict[str, Any]) -> dict[str, Any]:
    """The whole chain blueprint -> missions -> ingredients -> ore -> places -> location page.

    ``routes`` answers "what else of this blueprint is at this place": for every distinct set of a
    blueprint's mineable ingredients, ore -> location id -> the other ingredients found there.
    Clients look it up; they never intersect sets themselves.
    """
    pages, ores = mining_index(mining)
    page_ores = {page["id"]: {ore["name"] for ore in page["ores"]} for page in pages}
    missions = mission_rewards(merged)
    blueprints, routes, quality_profiles = [], {}, {}
    for blueprint in blueprint_rows(crafting):
        slots = blueprint.pop("qualitySlots")
        key = hashlib.sha256(json.dumps(slots, sort_keys=True).encode()).hexdigest()[:16]
        quality_profiles.setdefault(key, slots)
        blueprint["qualityKey"] = key
        for material in blueprint["materials"]:
            material["mineable"] = material["name"] in ores
        mineable = []
        for material in blueprint["materials"]:
            if material["mineable"] and material["name"] not in mineable:
                mineable.append(material["name"])
        row = {**blueprint, "ores": mineable, "missionGroups": missions.get(blueprint["id"], [])}
        if len(mineable) > 1:
            key = "|".join(sorted(mineable, key=str.casefold))
            row["routeKey"] = key
            if key not in routes:
                table = {}
                for ore in mineable:
                    here = {}
                    for place in ores[ore]["places"]:
                        others = [o for o in mineable if o != ore and o in page_ores.get(place["locationId"], ())]
                        if others:
                            here[place["locationId"]] = others
                    if here:
                        table[ore] = here
                routes[key] = table
        blueprints.append(row)
    return {"schema": INDEX_SCHEMA, "blueprints": blueprints, "ores": ores, "routes": routes,
            "locationPages": pages, "qualityProfiles": quality_profiles,
            "units": {"SCU": "Standard cargo units, as SCMDB shows crafting resources",
                      "pcs": "whole items (hand- or ROC-mined gems and other items)"},
            "coverage": {"blueprints": len(blueprints),
                         "withMissions": sum(bool(row["missionGroups"]) for row in blueprints),
                         "withOres": sum(bool(row["ores"]) for row in blueprints),
                         "withLocations": sum(any(ores[o]["places"] for o in row["ores"]) for row in blueprints)}}


def element_rows(mining: dict[str, Any]) -> list[dict[str, Any]]:
    elements = require_mapping(mining.get("mineableElements"), "mining mineableElements")
    rows = []
    for element_id, value in elements.items():
        element = require_mapping(value, f"mineable element {element_id}")
        name = element.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError(f"mineable element {element_id} has no name")
        row = {"id": element_id, "name": name}
        row.update(pick_fields(element, (
            "materialName", "rarity", "scanSignature", "groundScanSignature", "fpsScanSignature",
            "density", "instability", "resistance", "optimalWindowMidpoint", "optimalWindowRandomness",
            "optimalWindowThinness", "explosionMultiplier", "clusterFactor", "qualityBands",
        )))
        rows.append(row)
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["id"]))


def composition_rows(mining: dict[str, Any]) -> list[dict[str, Any]]:
    compositions = require_mapping(mining.get("compositions"), "mining compositions")
    rows = []
    for composition_id, value in compositions.items():
        composition = require_mapping(value, f"composition {composition_id}")
        name = composition.get("name")
        parts = require_list(composition.get("parts"), f"composition {composition_id} parts")
        if not isinstance(name, str) or not name:
            raise ValueError(f"composition {composition_id} has no name")
        clean_parts = []
        for part in parts:
            clean_parts.append(pick_fields(require_mapping(part, f"composition {composition_id} part"), (
                "elementGuid", "elementName", "probability", "minPercent", "maxPercent", "curveExponent", "qualityScale",
            )))
        rows.append({"id": composition_id, "name": name,
                     **pick_fields(composition, ("minimumDistinctElements",)), "parts": clean_parts})
    return sorted(rows, key=lambda row: (row["name"].casefold(), row["id"]))


def location_rows(mining: dict[str, Any], *, salvage: bool) -> list[dict[str, Any]]:
    locations = require_list(mining.get("locations"), "mining locations")
    rows = []
    for location in locations:
        loc = require_mapping(location, "location")
        groups = require_list(loc.get("groups"), "location groups")
        clean_groups = []
        for group in groups:
            value = require_mapping(group, "location group")
            name = value.get("groupName")
            is_salvage = isinstance(name, str) and name.startswith("Salvage_")
            is_mining = isinstance(name, str) and name in {
                "SpaceShip_Mineables", "SpaceShip_Mineables_Rare", "GroundVehicle_Mineables", "FPS_Mineables",
            }
            if is_salvage != salvage or (not salvage and not is_mining):
                continue
            deposits = require_list(value.get("deposits"), f"location group {name} deposits")
            clean_groups.append({
                **pick_fields(value, ("groupName", "groupProbability")),
                "deposits": [pick_fields(require_mapping(deposit, "deposit"), (
                    "flatIndex", "relativeProbability", "compositionGuid", "clusteringPresetGuid", "presetName",
                )) for deposit in deposits],
            })
        if clean_groups:
            rows.append({**pick_fields(loc, ("presetFile", "presetGuid", "locationName", "system", "locationType")),
                         "groups": clean_groups})
    return sorted(rows, key=lambda row: (str(row.get("system", "")).casefold(), str(row.get("locationName", "")).casefold()))


def signatures(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for element in elements:
        values = pick_fields(element, ("scanSignature", "groundScanSignature", "fpsScanSignature"))
        if not values:
            continue
        display = element.get("materialName") or element["name"].split(" (")[0]
        rows.append({"name": display, "elementId": element["id"], **values})
    return sorted(rows, key=lambda row: (str(row["name"]).casefold(), row["elementId"]))


def mirror_versions(source: Path) -> dict[str, str]:
    """{'live': '4.10.3-live.13220821', 'ptu': '5.0.0-ptu.13461600'} from the mirror's latest.json."""
    latest = require_mapping(read_json(source / "data" / "latest.json"), "latest.json")
    channels = require_mapping(latest.get("channels"), "latest.json channels")
    return {name: str(require_mapping(info, f"latest.json channel {name!r}").get("version") or "")
            for name, info in channels.items()}


def major_minor(version: str) -> str:
    return ".".join(version.split("-")[0].split(".")[:2])


def data_channel_for(served: str, game: str | None, versions: dict[str, str]) -> str:
    """Which mirror set serves `served` (live/ptu) for a game of version `game` (e.g. '5.0').

    The channel's own set when it matches the game (or no game version is given). Otherwise the
    nearest honest choice: another mirror set of the same major.minor (19.12.2026: LIVE went to 5.0 while
    the mirror's live set was still 4.10.3, its ptu set 5.0.0). The data keep their own channel and version
    in every file, so the apps' label says what the data really are ("PTU 5.0.0"), never "LIVE 5.0"."""
    own = versions.get(served, "")
    if not own:
        # 19.12.2026: the mirror dropped its ptu set when LIVE went to 5.0. A channel without its own set is served
        # by the other channel's set, labelled with that set's real channel and version (never relabelled).
        others = sorted(other for other, version in versions.items() if other != served and version)
        if others:
            return others[0]
    if not game or major_minor(own) == game:
        return served
    for other, version in versions.items():
        if other != served and major_minor(version) == game:
            return other
    return served


def build(source: Path, output: Path, *, channel: str, commit: str, exported_on: str,
          serves: str | None = None) -> dict[str, Any]:
    selected, mining, equipment, crafting, merged = source_files(source, channel)
    # Every file names the folder it lives in as "channel" (the apps use it to know which folder they loaded) and,
    # when the folder holds the nearest set of another channel, that set as "dataChannel" for the label.
    folder = serves or channel
    stamp = {"channel": folder, **({"dataChannel": channel} if folder != channel else {})}
    elements = element_rows(mining)
    data_version = mining["version"]
    mining_output = {
        "schema": 1, **stamp, "gameVersion": data_version,
        "elements": elements, "compositions": composition_rows(mining),
        "locations": location_rows(mining, salvage=False),
        "terrainLocations": mining.get("terrainLocations", []),
        "clusteringPresets": mining.get("clusteringPresets", {}),
        "refineries": mining.get("refineries", []), "refineryProfiles": mining.get("refineryProfiles", {}),
    }
    equipment_output = {
        "schema": 1, **stamp, "gameVersion": data_version,
        **pick_fields(equipment, ("globalParams", "lasers", "modules", "gadgets", "fpsTools")),
    }
    salvage_output = {
        "schema": 1, **stamp, "gameVersion": data_version,
        "locations": location_rows(mining, salvage=True),
    }
    signature_output = {
        "schema": 1, **stamp, "gameVersion": data_version, "elements": signatures(elements),
    }
    blueprints_output = {
        "schema": 1, **stamp, "gameVersion": data_version,
        **blueprint_index(crafting, mining, merged),
    }
    outputs = {
        "mining.json": mining_output,
        "equipment.json": equipment_output,
        "salvage.json": salvage_output,
        "signatures.json": signature_output,
        "blueprints.json": blueprints_output,
        "contracts.json": {"schema": 1, **stamp, "gameVersion": data_version, "contracts": contract_index(merged)},
        "mining_solver_vectors.json": {"schema": 1, "cases": solver_vectors(equipment)},
    }
    for filename, content in outputs.items():
        if filename == "contracts.json":
            (output / filename).write_text(json.dumps(content, ensure_ascii=False, sort_keys=True,
                                                      separators=(",", ":")) + "\n", encoding="utf-8")
        else:
            stable_write(output / filename, content)
    manifest = {
        "schema": 1,
        "source": "SCMDB",
        "sourceUrl": SOURCE_URL,
        "website": SCMDB_URL,
        "mirrorCommit": commit,
        **stamp,
        "gameVersion": data_version,
        **({"note": f"the mirror has no {folder} set for this game version yet: nearest set {channel} {data_version}"}
           if folder != channel else {}),
        "upstreamGeneratedAt": selected.get("generated_at"),
        "exportedOn": exported_on,
        "files": {
            filename: {"sha256": sha256(output / filename)}
            for filename in sorted(outputs)
        },
    }
    stable_write(output / "manifest.json", manifest)
    return manifest


def source_markdown(manifest: dict[str, Any]) -> str:
    return f"""# SCMDB data source

**Attribution:** [Data: SCMDB (scmdb.net)]({SCMDB_URL})

- Mirror: [{SOURCE_URL}]({SOURCE_URL})
- Pinned mirror commit: `{manifest['mirrorCommit']}`
- Channel / game version: `{manifest['channel']}` / `{manifest['gameVersion']}`{f"  (data: {manifest['dataChannel']} — {manifest['note']})" if manifest.get('dataChannel') else ""}
- Mirror data generated: `{manifest.get('upstreamGeneratedAt') or 'not supplied'}`
- Exported: `{manifest['exportedOn']}`

## Permission

SCMDB's author granted written permission on 2026-12-01 to use the data from the public
mirror, with attribution. The permission covers SC Signature; the data are not under the
MIT License of the source code.

## Licence note

At the pinned mirror commit, the repository contains only `data/` JSON files: it has
no `README` or `LICENSE` file.  Therefore this project does not infer or quote a
licence from the mirror; the written permission above and the attribution are kept
with every exported snapshot.

## Generated files

- `signatures.json`: scan-signature values for mineable elements.
- `mining.json`: elements, compositions, mineable locations, terrain, clustering and refineries.
- `equipment.json`: mining lasers, modules, gadgets and FPS tools.
- `salvage.json`: salvage spawn groups and their locations (not scanner RS values).
- `blueprints.json`: blueprints (ingredients in SCU or pieces, contracts by giver), ores with their
  places ordered by best yield, location pages, the "also here" routes for each ingredient set,
  and deduplicated quality profiles (first recipe option per slot, original SCMDB curves and minima).
- `contracts.json`: contract definitions, title templates, rewards and blueprint links for the PC.
- `mining_solver_vectors.json`: shared Python-generated breakability test cases.
- `manifest.json`: reproducibility metadata and SHA-256 hashes.
"""


def clone_pinned(destination: Path) -> Path:
    subprocess.run(["git", "clone", "--quiet", MIRROR_URL, str(destination)], check=True)
    subprocess.run(["git", "-C", str(destination), "checkout", "--quiet", "--detach", PINNED_COMMIT], check=True)
    actual = subprocess.check_output(["git", "-C", str(destination), "rev-parse", "HEAD"], text=True).strip()
    if actual != PINNED_COMMIT:
        raise ValueError(f"mirror checkout is {actual}, expected {PINNED_COMMIT}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="saved mirror checkout; avoids network")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--channel", choices=("live", "ptu", "all"), default="ptu")
    parser.add_argument("--live-game", metavar="MAJOR.MINOR",
                        help="the version LIVE runs (e.g. 5.0); a mirror live set of another version is replaced by the "
                             "nearest set of this version, labelled with its real channel and version")
    parser.add_argument("--date", default=dt.date.today().isoformat(), help="YYYY-MM-DD for reproducible exports")
    args = parser.parse_args()
    if args.channel == "all" and args.output:
        parser.error("--output names one folder; use it with --channel live or ptu")
    try:
        dt.date.fromisoformat(args.date)
    except ValueError as exc:
        parser.error(f"--date must be YYYY-MM-DD: {exc}")
    served = ("live", "ptu") if args.channel == "all" else (args.channel,)

    def export(source: Path) -> None:
        versions = mirror_versions(source)
        for channel in served:
            output = args.output or ROOT / "shared" / "scmdb" / channel
            game = args.live_game if channel == "live" else None
            data = data_channel_for(channel, game, versions)
            manifest = build(source, output, channel=data, commit=PINNED_COMMIT, exported_on=args.date, serves=channel)
            (output / "SOURCE.md").write_text(source_markdown(manifest), encoding="utf-8")
            extra = f" (nearest set for {channel}" + (f" {game}" if game else "") + ")" if data != channel else ""
            print(f"SCMDB {manifest['gameVersion']} ({data}) -> {output}{extra}")

    if args.source_dir:
        source = args.source_dir.resolve()
        if (source / ".git").exists():
            actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
            if actual != PINNED_COMMIT:
                parser.error(f"mirror checkout is {actual}, expected {PINNED_COMMIT}")
        export(source)
    else:
        with tempfile.TemporaryDirectory(prefix="sc-signature-scmdb-") as temporary:
            export(clone_pinned(Path(temporary) / "SCMDB_DATA"))
    return 0


if __name__ == "__main__":  # pragma: no cover - exercised through the CLI
    raise SystemExit(main())
