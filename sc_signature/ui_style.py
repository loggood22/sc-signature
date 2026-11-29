"""Shared visual profiles for every native PC window.

The selected profile is read before Tk is created. Changing it in Settings is persisted for the next
launch; game-facing warning overlays still use their semantic caution/alert colours.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Dict


PROFILES: Dict[str, Dict[str, str]] = {
    "flight": {
        "bg": "#07131c", "panel": "#0b1b28", "panel_hi": "#122635", "line": "#3d718a",
        "fg": "#f2f5f7", "dim": "#96a3ae", "accent": "#8ddcf5", "safe": "#59e1ad",
        "caution": "#f4bb43", "alert": "#ea3e3a",
    },
    "tactical": {
        "bg": "#050a0e", "panel": "#0d171e", "panel_hi": "#14242e", "line": "#285566",
        "fg": "#f2f7f8", "dim": "#78909d", "accent": "#6fd6d0", "safe": "#59e1ad",
        "caution": "#f4bb43", "alert": "#ea3e3a",
    },
    "industrial": {
        "bg": "#0f0d09", "panel": "#1a1610", "panel_hi": "#282016", "line": "#655136",
        "fg": "#f5eee2", "dim": "#a6987c", "accent": "#e4ad52", "safe": "#7bd0a6",
        "caution": "#f4bb43", "alert": "#ea3e3a",
    },
    "glass": {
        "bg": "#09101a", "panel": "#162332", "panel_hi": "#223244", "line": "#38546b",
        "fg": "#f4f7fb", "dim": "#a2afc0", "accent": "#93d9ff", "safe": "#72d6b0",
        "caution": "#f4bb43", "alert": "#ea3e3a",
    },
}
PROFILE_IDS = tuple(PROFILES)


def profile(name: object) -> Dict[str, str]:
    """A copy of a known profile; unknown/corrupt settings safely fall back to Flight HUD."""
    return dict(PROFILES.get(str(name), PROFILES["flight"]))


def _configured_style() -> str:
    forced = os.environ.get("SCSIG_UI_STYLE")
    if forced in PROFILES:
        return forced
    path = None
    if os.environ.get("SCSIG_DATA_DIR"):
        path = Path(os.environ["SCSIG_DATA_DIR"]) / "config.json"
    elif getattr(sys, "frozen", False) and os.environ.get("LOCALAPPDATA"):
        path = Path(os.environ["LOCALAPPDATA"]) / "SCSignature" / "config.json"
    if path is not None:
        try:
            picked = json.loads(path.read_text(encoding="utf-8")).get("ui_style")
            if picked in PROFILES:
                return picked
        except (OSError, ValueError, TypeError):
            pass
    return "flight"


STYLE = _configured_style()
_P = profile(STYLE)
BG = _P["bg"]
PANEL = _P["panel"]
PANEL_HI = _P["panel_hi"]
LINE = _P["line"]
FG = _P["fg"]
DIM = _P["dim"]
ACCENT = _P["accent"]
SAFE = _P["safe"]
CAUTION = _P["caution"]
ALERT = _P["alert"]
