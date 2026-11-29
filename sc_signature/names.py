"""Human names for the game's internal ones.

The telemetry stream sends internal names: ship "GAMA_Hyun_947999705296"
(class "GAMA_Hyun", manufacturer empty), weapons "MXOX_NeutronRepeater_S3_<id>".
The four-letter prefix is the manufacturer code. A short hand-maintained
manufacturer table and the identifier's own words produce the display name;
unknown codes are shown as they are.
"""
from __future__ import annotations

import re
from typing import Dict, Optional, Tuple

# Item / component makers seen in ship loadouts (best effort, community naming).
ITEM_MAKERS: Dict[str, str] = {
    "MXOX": "MaxOx", "BEHR": "Behring", "KLWE": "Klaus & Werner", "GATS": "Gallenson Tactical",
    "APAR": "Apocalypse Arms", "HRST": "Hurston Dynamics", "AMRS": "Amon & Reese",
    "KBAR": "Knightbridge Arms", "PRAR": "Preacher Armaments", "JOKR": "Joker Engineering",
    "TOAG": "Torral Aggregate", "FSKI": "Firestorm Kinetics", "NOVP": "Nova Pyrotechnica",
    "KSAR": "Kastak Arms", "GMNI": "Gemini", "THCN": "Thermyte Concern", "SHIN": "Shubin Interstellar",
    "GRIN": "Greycat Industrial", "TMBL": "Tumbril", "VNCL": "Vanduul",
}

# Short, hand-maintained manufacturer table for telemetry identifiers. No ship database is used.
SHIP_MAKERS: Dict[str, str] = {
    "AEGS": "Aegis", "ANVL": "Anvil", "XIAN": "Aopoa", "XNAA": "Aopoa", "ARGO": "Argo",
    "BANU": "Banu", "CNOU": "Consolidated Outland", "CRUS": "Crusader", "DRAK": "Drake",
    "ESPR": "Esperia", "GAMA": "Gatac", "GRIN": "Greycat", "KRIG": "Kruger", "MISC": "MISC",
    "MRAI": "Mirai", "ORIG": "Origin", "RSI": "RSI", "TMBL": "Tumbril",
}

# Manufacturer code -> theme id of the tablet app (class_name prefix)
THEME_BY_CODE = {
    "AEGS": "aegis", "ANVL": "anvil", "XIAN": "aopoa", "XNAA": "aopoa", "ARGO": "argo", "BANU": "banu",
    "CNOU": "cnou", "CRUS": "crusader", "DRAK": "drake", "ESPR": "esperia", "GAMA": "gatac",
    "GRIN": "greycat", "KRIG": "kruger", "MISC": "misc", "MRAI": "mirai", "ORIG": "origin",
    "RSI": "rsi", "TMBL": "tumbril",
}

_ID_TAIL = re.compile(r"_\d{6,}$")

def _words(s: str) -> str:
    """'NeutronRepeater_S3' -> 'Neutron Repeater S3'."""
    s = s.replace("_", " ")
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def split_code(internal: str) -> Tuple[Optional[str], str]:
    """'GAMA_Hyun_9479...' -> ('GAMA', 'Hyun'); 'RSI_Aurora_MR' -> ('RSI', 'Aurora_MR')."""
    s = _ID_TAIL.sub("", internal or "")
    m = re.match(r"^([A-Z]{3,4})_(.+)$", s)
    if not m:
        return None, s
    return m.group(1), m.group(2)


def manufacturer_name(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    return SHIP_MAKERS.get(code) or ITEM_MAKERS.get(code)


def ship(class_name: str, name: str = "") -> Dict[str, Optional[str]]:
    """{'code','manufacturer','display','theme'} for a vehicle."""
    code, tail = split_code(class_name or name)
    display = _words(tail) if tail else (name or None)
    return {"code": code, "manufacturer": manufacturer_name(code), "display": display,
            "theme": THEME_BY_CODE.get(code or "")}


def item(internal: str) -> str:
    """'MXOX_NeutronRepeater_S3_947999705382' -> 'Neutron Repeater S3 · MaxOx'."""
    code, tail = split_code(internal)
    label = _words(tail) if tail else internal
    maker = manufacturer_name(code) if code else None
    if code and not maker:
        maker = code
    return f"{label} · {maker}" if maker else label


def seat(internal: str) -> str:
    """'GAMA_HYUN_PILOT_SEAT_947999705341' -> 'Pilot Seat'."""
    s = _ID_TAIL.sub("", internal or "")
    parts = [p for p in s.split("_") if p]
    words = [p for p in parts if p.upper() in {"PILOT", "COPILOT", "SEAT", "TURRET", "GUNNER", "ENGINEER",
                                               "REMOTE", "TOP", "BOTTOM", "LEFT", "RIGHT", "FRONT", "REAR",
                                               "NOSE", "TAIL", "CREW", "BED", "CONSOLE"}]
    return " ".join(w.capitalize() for w in words) or _words(s)
