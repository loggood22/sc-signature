"""config.json: next to the program when it runs from the source folder (or a portable copy),
in %LOCALAPPDATA%\\SCSignature when it was installed (see data_dir)."""
from __future__ import annotations

import copy
import json
import math
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict

CONFIG_VERSION = 11

DEFAULTS: Dict[str, Any] = {
    "config_version": CONFIG_VERSION,
    # Where the scan signature chip is: fixed, in the row just above the crosshair (seen on
    # 5120x1440: chips at y 450-515, i.e. ~15-19 % of the height above the centre).
    # Relative to the monitor centre, in units of the monitor HEIGHT (the HUD scales with it):
    # top-left offset dx, dy and size w, h. Default: 0.60 H wide (room for 1-3+ chips), 0.085 H high.
    "region_rel": {"monitor": 1, "dx": -0.30, "dy": -0.215, "w": 0.60, "h": 0.085},
    "auto_find_signature": True,  # in SCN/MIN, search the central play area when the usual row has no pin chip
    "reader": "chips",           # chips (find the pin chip) | plain (read the whole area as one number)
    "region": None,              # legacy absolute pixels {"left","top","width","height"}; used if set
    "interval_s": 0.25,          # how often the region is read (a read takes ~65 ms); a new number is read again
                                 # 0.1 s later to confirm it: chip on screen -> device <= ~0.5 s (owner 22.11)
    "stable_reads": 2,           # two matching reads; one unread background-distorted frame is tolerated
    "max_count": 15,             # global search cap for the integer multiplier N
    "near_tolerance_pct": 0.5,   # only used when there is no exact match
    "mode": "all",               # retained for compatibility; public scanner always shows every exact fit
    "ocr_backend": "auto",       # auto | windows | tesseract | macos
    # Interface language (tray menu, overlay, messages). English is deliberately independent of the OS locale.
    "language": "en",            # en | ru
    "ui_style": "flight",        # flight | tactical | industrial | glass (applies after restart)
    "tesseract_cmd": None,
    # The PC part lives in the tray; the overlay window is off by default (the iPad shows the answer).
    "overlay": {
        "show": False,
        "hold_s": 8.0,              # compact name stays this long after the signature disappears
        "alpha": 0.88,             # user-visible opacity, clamped to 0...1 by the Windows overlay
        "font_size": 22,
        "hotkey": "Ctrl+Shift+O", # passively polled; never registered or sent to the game
        # Percentage insets from the named corner of the current game window.  Unlike the old absolute
        # x/y pixels this follows the game to another monitor and scales with a changed resolution.
        "anchor": "top_right",
        "x_pct": 0.02,
        "y_pct": 0.04,
    },
    # A separate capture-excluded window around the game window. It is deliberately off until the owner
    # enables it in the tray; its state never changes the compact name plaque above.
    "threat_frame": {
        "enabled": False,
        "flashing": True,
        "rules": {
            "prox": {"minor": True, "major": True, "shape": "corners", "motion": "blink", "color": "auto", "width": 0},
            "misl": {"minor": True, "major": True, "shape": "zebra", "motion": "blink", "color": "auto", "width": 0},
            "shld": {"minor": False, "major": True, "shape": "gradient", "motion": "pulse", "color": "auto", "width": 0},
            "hit": {"minor": True, "major": True, "shape": "impact", "motion": "blink", "color": "auto", "width": 0},
        },
    },
    "lan": {
        # The one tablet switch: the PC listens (LAN only) and announces itself by Bonjour; nothing is sent
        # before an explicit or remembered pairing. The tablet always connects to the PC, never the reverse.
        "link_enabled": True,
        "port": 8765,
        "bind": "auto",          # "auto" = listen on all IPv4 adapters, including Windows Mobile Hotspot
        "bonjour": True,         # announce on the default-route adapter and Mobile Hotspot, each in its own scope
        "name": None,            # the name devices see; None = this PC's name
        "devices": [],           # paired devices: id, name, SHA-256 of the token (never the token), times
    },
    "control": {
        "allow": False,          # "Allow control from the tablet" - off until ticked in the tray menu or Settings
        "actionmaps": None,      # path to actionmaps.xml (read only); None = look in the usual places
    },
    "diagnostics": {
        # Explicit opt-in: text journals and OCR failure crops are both off until this is enabled.
        "help_improve": False,
    },
    "telemetry": {
        "enabled": True,         # local read-only game stream; an explicit saved off choice stays off
        "address": "127.0.0.1:2942",   # LIVE 4.10.201 default; other game ports are found automatically
        "publish_hz": 20,
    },
    "game": {
        # Auto follows the running StarCitizen.exe; explicit values are channel
        # directory names discovered by gamesetup (LIVE/PTU/EPTU/TECH-PREVIEW…).
        "channel": "Auto",
    },
}


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Where config.json and the TLS identity live.

    SCSIG_DATA_DIR wins (tests, the installer's checks). An installed copy (frozen, no portable.txt
    next to the exe) keeps them in %LOCALAPPDATA%\\SCSignature so updates and the uninstaller do not
    touch them; a source checkout or a portable copy keeps them next to the program, as before."""
    env = os.environ.get("SCSIG_DATA_DIR")
    if env:
        return Path(env)
    if getattr(sys, "frozen", False) and not (app_dir() / "portable.txt").exists():
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "SCSignature"
    return app_dir()


def bundled_dir() -> Path:
    """Where read-only bundled files live (PyInstaller unpacks to _MEIPASS)."""
    base = getattr(sys, "_MEIPASS", None)
    return Path(base) if base else app_dir()


def signatures_path() -> Path:
    """User-editable table next to the program wins over the bundled copy.

    The installed layout is unchanged since 0.5: the editable copy sits next to SCSignature.exe. Only the source
    tree moved its copy to shared/ (29.11, shorter repository root); the bundle keeps it under shared/ too."""
    local = app_dir() / "signatures.csv"
    return local if local.exists() else bundled_dir() / "shared" / "signatures.csv"


def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def _normalise_mapping_shapes(dst: Dict[str, Any], schema: Dict[str, Any]) -> None:
    """Keep object-valued settings usable when config.json was edited or truncated oddly."""
    for key, expected in schema.items():
        if not isinstance(expected, dict):
            continue
        value = dst.get(key)
        if not isinstance(value, dict):
            dst[key] = copy.deepcopy(expected)
            continue
        _normalise_mapping_shapes(value, expected)


def _int_or(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _float_or(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _bounded_number(value: Any, default: float | int, low: float, high: float, *, integer: bool = False) -> float | int:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    if not math.isfinite(number) or not low <= number <= high:
        return default
    return int(round(number)) if integer else number


def _normalise_scalar_settings(data: Dict[str, Any]) -> bool:
    """Validate runtime-critical numeric settings even when the file already claims the current version."""
    changed = False

    def put(mapping: Dict[str, Any], key: str, default: float | int, low: float, high: float,
            *, integer: bool = False) -> None:
        nonlocal changed
        value = _bounded_number(mapping.get(key), default, low, high, integer=integer)
        if mapping.get(key) != value or isinstance(mapping.get(key), bool):
            mapping[key] = value
            changed = True

    put(data, "interval_s", DEFAULTS["interval_s"], 0.05, 5.0)
    put(data, "stable_reads", DEFAULTS["stable_reads"], 1, 8, integer=True)
    put(data, "max_count", DEFAULTS["max_count"], 1, 100, integer=True)
    put(data, "near_tolerance_pct", DEFAULTS["near_tolerance_pct"], 0.0, 10.0)
    put(data["overlay"], "hold_s", DEFAULTS["overlay"]["hold_s"], 0.0, 120.0)
    put(data["overlay"], "alpha", DEFAULTS["overlay"]["alpha"], 0.0, 1.0)
    put(data["overlay"], "font_size", DEFAULTS["overlay"]["font_size"], 8, 96, integer=True)
    put(data["lan"], "port", DEFAULTS["lan"]["port"], 1, 65535, integer=True)
    put(data["telemetry"], "publish_hz", DEFAULTS["telemetry"]["publish_hz"], 1, 60, integer=True)
    if not isinstance(data["lan"].get("devices"), list):
        data["lan"]["devices"] = []
        changed = True
    return changed


class Config:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else data_dir() / "config.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._save_lock = threading.Lock()
        self.last_save_error: str | None = None
        self.data: Dict[str, Any] = copy.deepcopy(DEFAULTS)
        self._file_version = CONFIG_VERSION
        self._needs_save = False
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("config root must be a JSON object")
                if "config_version" not in raw:
                    self._file_version = 1
                else:
                    parsed_version = _int_or(raw.get("config_version"), -1)
                    if parsed_version < 1:
                        # A damaged version marker doesn't prove this is a v1 file.  Treating it as
                        # legacy would erase otherwise valid paired devices during the v4 migration.
                        self._file_version = CONFIG_VERSION
                        self._needs_save = True
                    else:
                        self._file_version = parsed_version
                _merge(self.data, raw)
            except (OSError, ValueError):
                pass  # broken file: keep defaults, it will be rewritten on save
        _normalise_mapping_shapes(self.data, DEFAULTS)
        self._migrate()

    def _migrate(self) -> None:
        """Older config.json files: bring settings whose meaning changed up to date."""
        d = self.data
        # Always normalise scalar values.  ``or`` used to short-circuit this call
        # for a damaged version marker, leaving otherwise repairable values such
        # as telemetry.publish_hz=[] in the live configuration.
        changed = _normalise_scalar_settings(d)
        changed = self._needs_save or changed
        if self._file_version < 3 and _float_or(d.get("interval_s", 0.5), 0.5) == 0.5:
            d["interval_s"] = DEFAULTS["interval_s"]     # 0.1.7: signature on the iPad within ~1 s
        rel = d.get("region_rel") or {}
        if "dx" not in rel or "left" in rel:     # 0.1.2 stored fractions of the width/height
            d["region_rel"] = copy.deepcopy(DEFAULTS["region_rel"])
        if _int_or(d.get("max_count", 0), 0) < DEFAULTS["max_count"]:
            d["max_count"] = DEFAULTS["max_count"]   # one global multiplier cap for every signature
        if d.get("telemetry", {}).get("address") == "127.0.0.1:50051":
            d["telemetry"]["address"] = DEFAULTS["telemetry"]["address"]
        d.setdefault("reader", DEFAULTS["reader"])
        if self._file_version < 2:
            d["overlay"]["show"] = False          # tray mode: no window over the game by default
        if self._file_version < 4:
            # protocol v2: the 4-digit PIN is gone (pairing code + token over TLS); old devices pair again
            d["lan"].pop("pin", None)
            d["lan"]["devices"] = []
        if self._file_version < 5:
            # 0.3.0: the Windows overlay follows a corner of the game window.  Legacy x/y were desktop
            # pixels and cannot be converted safely until the game exists, so start in the safe top-right.
            d["overlay"].pop("x", None)
            d["overlay"].pop("y", None)
        # Retired settings are dropped silently.
        for section, key in (("overlay", "content"), ("threat_frame", "width"), ("threat_frame", "color"),
                             ("lan", "enabled")):
            if key in d.get(section, {}):
                d[section].pop(key)
                changed = True
        for retired in ("hud", "mining"):
            if retired in d:
                d.pop(retired)
                changed = True
        if d.get("language") == "auto":
            d["language"] = "en"
            changed = True
        if self._file_version < 8:
            from .overlay import normalize_threat_rule
            for signal in DEFAULTS["threat_frame"]["rules"]:
                rule = d["threat_frame"]["rules"][signal]
                levels = {}
                for severity in ("minor", "major"):
                    effective = normalize_threat_rule(signal, rule, severity)
                    levels[severity] = {key: effective[key] for key in ("shape", "motion", "color", "width")}
                    levels[severity]["show"] = effective[severity]
                rule["levels"] = levels
        if self._file_version < 7 and _float_or(d.get("telemetry", {}).get("publish_hz", 10), 10) == 10:
            # LIVE sends vehicle frames at ~16 Hz. Do not make speed and instruments coarser than the game.
            d["telemetry"]["publish_hz"] = 20
        if self._file_version < 10:
            # The prerelease saved OCR failures by default. Public builds require fresh, explicit consent.
            d["diagnostics"].pop("save_failure_frames", None)
            d["diagnostics"]["help_improve"] = False
        if self._file_version < CONFIG_VERSION or d.get("config_version") != CONFIG_VERSION:
            d["config_version"] = CONFIG_VERSION
            changed = True
        if changed:
            self.save()

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value

    def save(self) -> bool:
        tmp = self.path.with_suffix(".tmp")
        with self._save_lock:
            # Several threads change settings (Tk, the device link, telemetry). Serialise a snapshot, and
            # retry once if another thread changed a dict while it was being copied.
            for attempt in range(2):
                try:
                    text = json.dumps(copy.deepcopy(self.data), indent=2, ensure_ascii=False)
                    break
                except (RuntimeError, TypeError, ValueError) as exc:
                    if attempt:
                        self.last_save_error = f"{type(exc).__name__}"
                        return False
            try:
                tmp.write_text(text, encoding="utf-8")
                os.replace(tmp, self.path)
                self.last_save_error = None
                return True
            except OSError as exc:
                self.last_save_error = f"{type(exc).__name__} (errno {exc.errno})"
                return False
