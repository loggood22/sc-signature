"""Interface language of the PC client.

All user-facing texts live in i18n.json ({"en": {key: text}, "ru": {key: text}}); code asks for them with
t(<key>, **fmt). The setting is config "language" = "en" | "ru"; English is the default on every system.
Game terms, ship / ore / module
names, key binding and action names are never translated - they stay as the game shows them.
"""
from __future__ import annotations

import json
import locale
import os
import sys
from pathlib import Path
from typing import Dict, Optional

_strings: Optional[Dict[str, Dict[str, str]]] = None
_lang = "en"


def strings() -> Dict[str, Dict[str, str]]:
    """The whole table (loaded once). Next to this module; the .exe bundles it into sc_signature/."""
    global _strings
    if _strings is None:
        p = Path(__file__).resolve().parent / "i18n.json"
        if not p.exists():
            from .config import bundled_dir
            p = bundled_dir() / "sc_signature" / "i18n.json"
        try:
            _strings = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _strings = {"en": {}, "ru": {}}
    return _strings


def available_languages() -> tuple[str, ...]:
    """Locale sections in i18n.json; adding one needs no Python change."""
    codes = tuple(strings())
    return ("en",) + tuple(code for code in codes if code != "en") if "en" in codes else codes


def system_language() -> str:
    """'ru' when the user's interface language is Russian, else 'en'."""
    if sys.platform == "win32":
        try:
            import ctypes
            return "ru" if (ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF) == 0x19 else "en"
        except Exception:
            pass
    names = [os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG")]
    try:
        names.append(locale.getlocale()[0] or "")
    except (ValueError, TypeError):
        pass
    for n in names:
        if n:
            return "ru" if n.lower().startswith("ru") else "en"
    return "en"


def resolve(setting: Optional[str]) -> str:
    """Config value -> 'en' | 'ru'; unknown and legacy auto values become English."""
    s = (setting or "en").lower()
    return s if s in available_languages() else "en"


def set_language(setting: Optional[str]) -> str:
    global _lang
    _lang = resolve(setting)
    return _lang


def current() -> str:
    return _lang


def t(key: str, **fmt) -> str:
    """Text for key in the current language (falls back to English, then to the key itself)."""
    table = strings()
    text = table.get(_lang, {}).get(key) or table.get("en", {}).get(key) or key
    if fmt:
        try:
            return text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            return text
    return text
