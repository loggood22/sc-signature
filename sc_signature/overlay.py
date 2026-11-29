"""Windows-only, read-only game overlay policy.

The overlay is a Tk window owned by the app. This module only changes that window; it
never opens the game process, injects code, installs hooks, or sends input.
Win32 calls are behind :class:`WindowsApi`, so the policy can be tested on any
OS with a small fake.
"""
from __future__ import annotations

import re
import json
import math
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

from .i18n import t


# Extended window styles documented by Microsoft.
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
OVERLAY_EX_STYLE = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
PLAQUE_EX_STYLE = WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW

GWL_EXSTYLE = -20
LWA_ALPHA = 0x00000002
WDA_EXCLUDEFROMCAPTURE = 0x00000011
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010

Rect = Dict[str, int]
DEFAULT_NAME_HOLD_S = 8.0
FOCUS_GRACE_S = 0.75
THREAT_WIDTH_MIN = 2
THREAT_WIDTH_MAX = 20
THREAT_PULSE_HZ = 3.0   # owner 23.11: a bit faster; 3 Hz is the photosensitivity ceiling
# Owner 23.11: shields (and most other panels) sit in caution almost all the time — only real threats light the frame.
THREAT_PRIORITY = ("prox", "misl", "shld", "hit")
THREAT_OPACITY = 1.0   # owner 23.11: fully saturated like the tablet frame; 0.45 was too faint on the PC
THREAT_LABEL_BASE_PX = 20  # owner 23.11: still «огромная» at 1440p (scale 2 → 44 px) — label no longer grows with height
THREAT_COLOR_CHOICES = ("red", "yellow_black", "white", "turquoise", "ship")
THREAT_RULE_COLORS = ("auto",) + THREAT_COLOR_CHOICES
THREAT_SHAPES = ("corners", "gradient", "zebra", "impact")
THREAT_MOTIONS = ("steady", "pulse", "blink")


def normalize_threat_rule(key: str, value: object, severity: Optional[str] = None) -> Dict[str, Any]:
    defaults = {
        "prox": {"minor": True, "major": True, "shape": "corners", "motion": "blink", "color": "auto", "width": 0},
        "misl": {"minor": True, "major": True, "shape": "zebra", "motion": "blink", "color": "auto", "width": 0},
        "shld": {"minor": False, "major": True, "shape": "gradient", "motion": "pulse", "color": "auto", "width": 0},
        "hit": {"minor": True, "major": True, "shape": "impact", "motion": "blink", "color": "auto", "width": 0},
    }[key].copy()
    if isinstance(value, dict):
        for field in defaults:
            if field in value and (field not in ("minor", "major") or isinstance(value[field], bool)):
                defaults[field] = value[field]
        levels = value.get("levels")
        specific = levels.get(severity) if isinstance(levels, dict) else None
        if severity in ("minor", "major") and isinstance(specific, dict):
            for field in ("shape", "motion", "color", "width"):
                if field in specific:
                    defaults[field] = specific[field]
            if isinstance(specific.get("show"), bool):
                defaults[severity] = specific["show"]
    defaults["minor"] = bool(defaults.get("minor"))
    defaults["major"] = bool(defaults.get("major"))
    defaults["shape"] = defaults.get("shape") if defaults.get("shape") in THREAT_SHAPES else "corners"
    defaults["motion"] = defaults.get("motion") if defaults.get("motion") in THREAT_MOTIONS else "blink"
    defaults["color"] = defaults.get("color") if defaults.get("color") in THREAT_RULE_COLORS else "auto"
    try:
        width = round(float(defaults.get("width", 0)))
        defaults["width"] = clamp_threat_width(width) if width > 0 else 0
    except (TypeError, ValueError, OverflowError):
        defaults["width"] = 0
    return defaults


@dataclass(frozen=True)
class ThreatPalette:
    """The warning colours shared conceptually by PC, Android and iOS."""
    main: str
    stripe: str
    plaque: str = "#111820"


def threat_color_setting(value: object) -> str:
    value = str(value or "red").lower()
    return value if value in THREAT_COLOR_CHOICES else "red"


def threat_palette(value: object, ship_accent: str = "#A9C7E3") -> ThreatPalette:
    main = {
        "red": "#EA1F1A",
        "yellow_black": "#F2C14E",
        "white": "#F4F4F4",
        "turquoise": "#27D7D0",
        "ship": ship_accent if re.fullmatch(r"#[0-9a-fA-F]{6}", ship_accent or "") else "#A9C7E3",
    }[threat_color_setting(value)]
    return ThreatPalette(main=main.upper(), stripe="#111820")


def threat_border_gradient(accent: str, layers: int) -> Tuple[str, ...]:
    """Keep the selected thickness, but fade its inner edge so the warning is less abrasive."""
    layers = max(1, int(layers))
    rgb = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5))
    if layers == 1:
        return (accent.upper(),)
    result = []
    for layer in range(layers):
        strength = 1.0 - 0.58 * layer / (layers - 1)
        result.append("#" + "".join(f"{round(channel * strength):02X}" for channel in rgb))
    return tuple(result)


def threat_plaque_foreground(accent: str) -> str:
    """A softer alert tint uses all RGB subpixels; saturated red stays on the frame itself."""
    rgb = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(channel + (255 - channel) * 0.45):02X}" for channel in rgb)


def _rgba_color(value: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5)) + (max(0, min(255, int(alpha))),)


def _threat_frame_bitmap(width_px: int, height_px: int, presentation: "ThreatPresentation",
                         palette: "ThreatPalette", line_width: int, scale: float,
                         pixels_per_point: float) -> object:
    """Composite every warning element into one protected RGBA surface.

    A single top-level HWND gives SetWindowDisplayAffinity one strict all-or-nothing target.  It also
    keeps the smooth plaque and shield glow without allocating six separately protected windows.
    """
    from PIL import Image, ImageDraw

    width_px, height_px = max(1, int(width_px)), max(1, int(height_px))
    line_width = max(1, int(line_width))
    image = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    w, h = width_px - 1, height_px - 1
    inset = max(1, line_width // 2 + 1)
    accent = _rgba_color(palette.main)
    stripe = _rgba_color(palette.stripe)
    gradient = threat_border_gradient(palette.main, line_width)

    for layer, color in enumerate(gradient, start=1):
        draw.rectangle((layer, layer, w - layer, h - layer), outline=_rgba_color(color), width=1)

    if presentation.pattern == "zebra":
        spacing = max(round(14 * scale), line_width * 3)
        cut = max(4, round(8 * scale))
        stripe_width = max(2, round(4 * scale))
        for x in range(-spacing, w + spacing, spacing):
            draw.polygon((x, inset + line_width, x + cut, 0, x + cut + stripe_width, 0,
                          x + stripe_width, inset + line_width), fill=stripe)
            draw.polygon((x, h - inset - line_width, x + cut, h,
                          x + cut + stripe_width, h, x + stripe_width, h - inset - line_width), fill=stripe)
        for y in range(-spacing, h + spacing, spacing):
            draw.polygon((inset + line_width, y, 0, y + cut, 0, y + cut + stripe_width,
                          inset + line_width, y + stripe_width), fill=stripe)
            draw.polygon((w - inset - line_width, y, w, y + cut, w, y + cut + stripe_width,
                          w - inset - line_width, y + stripe_width), fill=stripe)
    elif presentation.pattern == "shield_segments":
        rail = inset + line_width + 3
        stroke = max(1, line_width - 1)
        for lo, hi in ((0.08, 0.28), (0.38, 0.62), (0.72, 0.92)):
            draw.line((w * lo, rail, w * hi, rail), fill=accent, width=stroke)
            draw.line((w * lo, h - rail, w * hi, h - rail), fill=accent, width=stroke)
            draw.line((rail, h * lo, rail, h * hi), fill=accent, width=stroke)
            draw.line((w - rail, h * lo, w - rail, h * hi), fill=accent, width=stroke)
        top, bottom, left, right, reach = _shield_gradient_edge_bitmaps(
            width_px, height_px, line_width, palette.main, round(scale, 3), presentation.level)
        image.alpha_composite(top, (0, 0))
        image.alpha_composite(bottom, (0, height_px - reach))
        image.alpha_composite(left, (0, 0))
        image.alpha_composite(right, (width_px - reach, 0))
    elif presentation.pattern == "impact_ticks":
        reach = max(7, line_width * 3)
        stroke = max(1, line_width - 1)
        for fraction in (0.08, 0.50, 0.92):
            x, y = w * fraction, h * fraction
            draw.line((x - reach, inset, x, inset + reach), fill=accent, width=stroke)
            draw.line((x, h - inset - reach, x + reach, h - inset), fill=accent, width=stroke)
            draw.line((inset, y - reach, inset + reach, y), fill=accent, width=stroke)
            draw.line((w - inset - reach, y, w - inset, y + reach), fill=accent, width=stroke)
    else:
        corner = max(round(42 * scale), line_width * 4)
        corner_width = max(line_width + 2, round(line_width * 1.65))
        for points in (
            (inset, corner, inset, inset, corner, inset),
            (w - corner, inset, w - inset, inset, w - inset, corner),
            (w - inset, h - corner, w - inset, h - inset, w - corner, h - inset),
            (corner, h - inset, inset, h - inset, inset, h - corner),
        ):
            draw.line(points, fill=_rgba_color(gradient[-1]), width=corner_width, joint="curve")
            draw.line(points, fill=accent, width=max(1, corner_width - 2), joint="curve")

    # A shield warning may be active behind a higher-priority proximity/missile warning. Preserve
    # its soft edge without creating another native window.
    if presentation.annunciator != "shld" and "shld" in presentation.active:
        top, bottom, left, right, reach = _shield_gradient_edge_bitmaps(
            width_px, height_px, line_width, palette.main, round(scale, 3), presentation.level)
        image.alpha_composite(top, (0, 0))
        image.alpha_composite(bottom, (0, height_px - reach))
        image.alpha_composite(left, (0, 0))
        image.alpha_composite(right, (width_px - reach, 0))

    plaque_scale = min(1.0, scale)
    font_size = max(14, round(THREAT_LABEL_BASE_PX * plaque_scale))
    plaque = _threat_plaque_bitmap(
        threat_plaque_text(presentation), font_size, palette.main, palette.plaque,
        max(1, line_width // 2), plaque_scale, pixels_per_point,
        threat_plaque_foreground(palette.main), 0, presentation.annunciator)
    if plaque is not None:
        image.alpha_composite(plaque, ((width_px - plaque.width) // 2, 1))
    # Blinking and pulsing are the window's constant alpha (update_rgba_window), so this full-window
    # bitmap is rebuilt only when the warning itself changes, never per animation frame.
    return image


@lru_cache(maxsize=8)
def _shield_gradient_edge_bitmaps(width_px: int, height_px: int, line_width: int, accent: str,
                                  scale: float, level: str) -> Tuple[object, ...]:
    """Four RGBA strips whose inner edge fades to real (per-pixel) transparency."""
    from PIL import Image

    width_px, height_px = max(1, int(width_px)), max(1, int(height_px))
    reach = max(line_width + 4, round(
        {"weak": 24, "medium": 42, "strong": 64}.get(level, 42) * min(1.5, float(scale))))
    start = min(reach - 1, max(1, int(line_width) + 2))
    rgb = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5))
    alpha = []
    span = max(1, reach - start - 1)
    for distance in range(reach):
        if distance < start:
            alpha.append(0)
            continue
        fraction = 1.0 - (distance - start) / span
        alpha.append(round(255 * 0.62 * fraction * fraction))

    top = Image.new("RGBA", (width_px, reach), (*rgb, 255))
    top.putalpha(Image.frombytes("L", (1, reach), bytes(alpha)).resize((width_px, reach)))
    bottom = top.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    left = Image.new("RGBA", (reach, height_px), (*rgb, 255))
    left.putalpha(Image.frombytes("L", (reach, 1), bytes(alpha)).resize((reach, height_px)))
    right = left.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return top, bottom, left, right, reach


def threat_layout_scale(height_px: object) -> float:
    try:
        height = float(height_px)
    except (TypeError, ValueError):
        height = 720.0
    return max(0.75, min(2.0, height / 720.0))


def threat_plaque_width_cap(width_px: object, height_px: object) -> int:
    """Cap from height so a 32:9 window never stretches the warning plaque."""
    try:
        width = max(1, int(width_px))
        height = max(1, int(height_px))
    except (TypeError, ValueError):
        width, height = 1280, 720
    return min(round(height * 0.58), width - 4)


@dataclass(frozen=True)
class ThreatPresentation:
    """Colour-independent threat-frame state derived from local telemetry."""
    severity: str
    annunciator: str
    label: str
    striped: bool
    flashes: bool
    perimeter: bool
    level: str = "medium"
    active: Tuple[str, ...] = ()
    shape: str = "auto"
    motion: str = "auto"
    color: str = "auto"
    width: int = 0

    @property
    def pattern(self) -> str:
        if self.shape in THREAT_SHAPES:
            return {"corners": "solid_corners", "gradient": "shield_segments",
                    "zebra": "zebra", "impact": "impact_ticks"}[self.shape]
        if self.striped:
            return "zebra"
        if self.annunciator == "shld":
            return "shield_segments"
        if self.annunciator == "hit":
            return "impact_ticks"
        return "solid_corners"


_THREAT_LABELS = {
    "prox": "threat.prox", "misl": "threat.misl", "hit": "threat.hit", "shld": "threat.shld",
    "pwr": "threat.pwr", "wpn": "threat.wpn", "thr": "threat.thr", "cool": "threat.cool",
    "qdrv": "threat.qdrv", "radr": "threat.radr",
}


def clamp_threat_width(value: object) -> int:
    """Threat-frame width promised by the tray: an integer from 2 through 20 px."""
    try:
        width = round(float(value))
    except (TypeError, ValueError):
        width = 4
    return max(THREAT_WIDTH_MIN, min(THREAT_WIDTH_MAX, width))


def threat_presentation(telemetry: Optional[Dict[str, Any]], rules: Optional[Dict[str, Any]] = None) -> Optional[ThreatPresentation]:
    """Pick the strongest alert, then the stable PROX/MISL priority within that level."""
    # Never keep a cockpit warning alive from the last cached frame after the game's gRPC stream
    # has stopped.  Older synthetic callers don't carry status/age, so only enforce fields that are
    # explicitly present in a real TelemetryState snapshot.
    telemetry = telemetry or {}
    status = telemetry.get("status")
    if status is not None and status not in ("live", "demo"):
        return None
    age = telemetry.get("age")
    if isinstance(age, dict):
        try:
            if float(age.get("vehicle", float("inf"))) > 2.0:
                return None
        except (TypeError, ValueError, OverflowError):
            return None
    frames = telemetry.get("frames") or {}
    state = (frames.get("vehicle") or {}).get("state") or {}
    annunciators = state.get("annunciators") or {}
    if not isinstance(annunciators, dict):
        return None
    levels = (
        ("strong", "major", "MAJOR_FLASHING"),
        ("medium", "major", "MAJOR_ON"),
        ("weak", "minor", "MINOR_FLASHING"),
        ("weak", "minor", "MINOR_ON"),
    )
    for level, severity, expected in levels:
        enabled = {key: normalize_threat_rule(key, (rules or {}).get(key), severity) for key in THREAT_PRIORITY}
        active = tuple(key for key in THREAT_PRIORITY
                       if str(annunciators.get(key) or "").upper() == expected
                       and enabled[key][severity])
        if active:
            rule = enabled[active[0]]
            return ThreatPresentation(
                severity=severity,
                annunciator=active[0],
                label=" · ".join(t(_THREAT_LABELS[key]) for key in active),
                striped="misl" in active,
                flashes=expected.endswith("_FLASHING"),
                perimeter=True,
                level=level,
                active=active,
                shape=rule["shape"],
                motion=rule["motion"],
                color=rule["color"],
                width=rule["width"],
            )
    return None


def demo_threat_presentation(state: Optional[str]) -> Optional[ThreatPresentation]:
    if state in ("prox", "major"):
        return ThreatPresentation("major", "prox", t("threat.prox"), False, True, True, "strong", ("prox",))
    if state == "misl":
        return ThreatPresentation("major", "misl", t("threat.misl"), True, True, True, "strong", ("misl",))
    if state == "minor":
        return ThreatPresentation("minor", "prox", t("threat.prox"), False, False, True, "weak", ("prox",))
    if state == "shld":
        return ThreatPresentation("major", "shld", t("threat.shld"), False, True, True, "strong", ("shld",))
    if state == "hit":
        return ThreatPresentation("major", "hit", t("threat.hit"), False, True, True, "strong", ("hit",))
    return None


def threat_level_mark(severity: str) -> str:
    """The level as a glyph, not only as a colour (the owner is colour-blind): «!» minor, «!!» major.

    Plain ASCII so every plaque font has it; short enough that the plaque keeps its minimum width."""
    return "!!" if severity == "major" else "!"


def threat_plaque_text(presentation: "ThreatPresentation") -> str:
    return f"{presentation.label.upper()} {threat_level_mark(presentation.severity)}"


def threat_level_style(presentation: ThreatPresentation) -> Tuple[ThreatPalette, int]:
    """Owner-approved semantic scale: weak yellow 2 px, medium red 3 px, strong red 4 px."""
    if presentation.level == "weak":
        return threat_palette("yellow_black"), 2
    if presentation.level == "strong":
        return threat_palette("red"), 4
    return threat_palette("red"), 3


def threat_should_show(enabled: bool, telemetry_available: bool, presentation: Optional[ThreatPresentation],
                       game_hwnd: Optional[int], foreground_hwnd: Optional[int],
                       focus_allowed: Optional[bool] = None) -> bool:
    """Show only over the active game process.

    Windowed Star Citizen can move focus between more than one top-level HWND owned by
    StarCitizen.exe.  Exact HWND equality remains the safe fallback for tests and older
    callers; WindowsApi.same_process supplies the process-aware answer in the app.
    """
    focused = foreground_hwnd == game_hwnd if focus_allowed is None else bool(focus_allowed)
    return bool(enabled and telemetry_available and presentation and game_hwnd and foreground_hwnd and focused)


def threat_pulse(now: float, flashes: bool, flashing_enabled: bool,
                 presentation: Optional[ThreatPresentation] = None) -> float:
    """Shield loss breathes smoothly and faster with severity; other flashing alerts stay crisp at 3 Hz."""
    if not flashing_enabled:
        return 1.0
    motion = presentation.motion if presentation is not None else "auto"
    if motion == "steady":
        return 1.0
    if motion == "pulse" or (motion == "auto" and presentation is not None and "shld" in (presentation.active or (presentation.annunciator,))):
        hz, low = {
            "weak": (0.7, 0.52),
            "medium": (1.3, 0.30),
            "strong": (2.4, 0.12),
        }.get(presentation.level, (1.3, 0.30))
        wave = 0.5 + 0.5 * math.sin(float(now) * math.tau * hz - math.pi / 2.0)
        return low + (1.0 - low) * wave
    if motion == "auto" and not flashes:
        return 1.0
    phase = (float(now) * THREAT_PULSE_HZ) % 1.0
    return 1.0 if phase < 0.5 else 0.12


@lru_cache(maxsize=4)
def _theme_accents(path: str) -> Dict[str, str]:
    try:
        themes = json.loads(Path(path).read_text(encoding="utf-8")).get("themes", [])
    except (OSError, ValueError, TypeError):
        themes = []
    out = {str(row.get("id")): str(row.get("accent")) for row in themes
           if re.fullmatch(r"#[0-9a-fA-F]{6}", str(row.get("accent") or ""))}
    out.setdefault("default", "#A9C7E3")
    return out


def threat_accent(telemetry: Optional[Dict[str, Any]], themes_path: Optional[Path] = None) -> str:
    """Use the same manufacturer accent as the tablet, falling back to the neutral theme."""
    if themes_path is None:
        from .config import bundled_dir
        themes_path = bundled_dir() / "shared" / "themes.json"
    state = ((((telemetry or {}).get("frames") or {}).get("vehicle") or {}).get("state") or {})
    theme = state.get("theme") or "default"
    accents = _theme_accents(str(themes_path))
    return accents.get(str(theme), accents["default"])


@dataclass(frozen=True)
class OverlayText:
    """The one line shown by the local plaque; deliberately contains no LAN state."""
    main: str = ""
    visible: bool = False


def overlay_hold_s(value: object) -> float:
    """How long the compact name remains after its last observation."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = DEFAULT_NAME_HOLD_S
    return max(0.0, min(60.0, seconds))


def signature_answer(scan: Optional[Dict[str, Any]]) -> str:
    """The short answer sent to the tablet and reused verbatim by the compact overlay."""
    if not scan or scan.get("status") not in ("exact", "near"):
        return ""
    answer = scan.get("answer")      # scanner.result_payload always fills it when there is a candidate
    return answer.strip() if isinstance(answer, str) else ""


def signature_line(scan: Optional[Dict[str, Any]]) -> str:
    """Owner 23.11: «сигнатура и название» — e.g. «14 000 · Обломки ×7». Number as on the game screen."""
    answer = signature_answer(scan)
    try:
        value = int((scan or {}).get("value"))
    except (TypeError, ValueError):
        return answer
    return f"{value:,}".replace(",", " ") + " · " + answer if answer else f"{value:,}".replace(",", " ")


def _fresh(timestamp: object, limit: float, now: float) -> bool:
    if timestamp is None:
        return True
    try:
        return now - float(timestamp) <= limit
    except (TypeError, ValueError):
        return False


def _recognized_scan(scan: Optional[Dict[str, Any]], now: float, hold_s: float) -> Optional[Dict[str, Any]]:
    observed = (scan or {}).get("seen_time", (scan or {}).get("time"))
    if not signature_answer(scan) or not _fresh(observed, hold_s, now):
        return None
    return scan


def overlay_text(scan: Optional[Dict[str, Any]], _unused: Optional[Dict[str, Any]],
                 now: Optional[float] = None, hold_s: object = DEFAULT_NAME_HOLD_S) -> OverlayText:
    """Build the one-line plaque from local observations only. No server or connection is accepted here."""
    current_time = time.time() if now is None else float(now)
    keep = overlay_hold_s(hold_s)
    recognized = _recognized_scan(scan, current_time, keep)
    if recognized:
        return OverlayText(main=signature_line(recognized), visible=True)
    return OverlayText()


def clamp_alpha(value: object) -> float:
    """Configured window opacity, from fully invisible to fully opaque."""
    try:
        alpha = float(value)
    except (TypeError, ValueError):
        alpha = 0.88
    return max(0.0, min(1.0, alpha))


def transparency_percent(alpha: object) -> int:
    """User-facing transparency: 0% is opaque, 100% is invisible."""
    return round((1.0 - clamp_alpha(alpha)) * 100)


def alpha_from_transparency(percent: object) -> float:
    """Convert the user-facing transparency slider to native window opacity."""
    try:
        value = float(percent)
    except (TypeError, ValueError):
        value = 12.0
    return clamp_alpha(1.0 - max(0.0, min(100.0, value)) / 100.0)


def fixed_overlay_size(entries: Iterable[object], max_count: int, font_size: int,
                       measure: Optional[Callable[[str], int]] = None) -> Tuple[int, int]:
    """A stable plaque extent derived from the widest possible dictionary answer, never from current text."""
    size = max(12, int(font_size))
    longest = "999 999 · Unknown signature ×99"
    for entry in entries:
        try:
            count = min(max(1, int(max_count)), max(1, int(getattr(entry, "max_count", 0) or max_count)))
            value = f"{int(getattr(entry, 'base')) * count:,}".replace(",", " ")
            candidate = f"{value} · {getattr(entry, 'name')} ×{count}"
        except (TypeError, ValueError, AttributeError):
            continue
        if len(candidate) > len(longest):
            longest = candidate
    # Segoe UI bold averages about 0.62 em for these strings. The extra 2 em is deliberate breathing room.
    width = max(420, round((len(longest) * 0.68 + 2.0) * size))
    if measure is not None:   # testers 23.11: text overflowed (Windows display scaling) — trust the real font metrics
        try:
            width = max(width, int(measure("≈ " + longest)) + 3 * size)
        except Exception:
            pass
    return width, max(48, round(size * 2.1))


class FocusGrace:
    """Keep a shown plaque through a momentary foreground-window blip."""

    def __init__(self, grace_s: float = FOCUS_GRACE_S) -> None:
        self.grace_s = max(0.0, float(grace_s))
        self._game_hwnd: Optional[int] = None
        self._focused_at: Optional[float] = None

    def allows(self, game_hwnd: Optional[int], foreground_hwnd: Optional[int],
               now: Optional[float] = None) -> bool:
        current = time.monotonic() if now is None else float(now)
        if game_hwnd and foreground_hwnd == game_hwnd:
            self._game_hwnd = game_hwnd
            self._focused_at = current
            return True
        return bool(game_hwnd and game_hwnd == self._game_hwnd and self._focused_at is not None
                    and current - self._focused_at <= self.grace_s)


def should_show(enabled: bool, adjusting: bool, game_hwnd: Optional[int], foreground_hwnd: Optional[int],
                content_ready: bool = True, focus_allowed: Optional[bool] = None) -> bool:
    """Normal visibility needs content and recent game focus (exact unless a caller supplies hysteresis)."""
    focused = foreground_hwnd == game_hwnd if focus_allowed is None else bool(focus_allowed)
    return bool(adjusting or (content_ready and enabled and game_hwnd and focused))


def _anchor_parts(anchor: object) -> Tuple[str, str]:
    value = str(anchor or "top_right")
    if value not in {"top_left", "top_right", "bottom_left", "bottom_right"}:
        value = "top_right"
    return tuple(value.split("_", 1))  # type: ignore[return-value]


def position_for(game: Rect, size: Tuple[int, int], placement: Dict[str, object]) -> Tuple[int, int]:
    """Turn corner-relative percentage offsets into physical screen pixels."""
    vertical, horizontal = _anchor_parts(placement.get("anchor"))
    width, height = max(1, int(size[0])), max(1, int(size[1]))
    try:
        ox = max(0.0, min(1.0, float(placement.get("x_pct", 0.02))))
        oy = max(0.0, min(1.0, float(placement.get("y_pct", 0.04))))
    except (TypeError, ValueError):
        ox, oy = 0.02, 0.04
    dx, dy = round(ox * game["width"]), round(oy * game["height"])
    x = game["left"] + dx if horizontal == "left" else game["left"] + game["width"] - width - dx
    y = game["top"] + dy if vertical == "top" else game["top"] + game["height"] - height - dy
    return int(x), int(y)


def placement_for(game: Rect, window: Rect) -> Dict[str, object]:
    """Store a dragged window as percentages from its nearest game-window corner."""
    left = window["left"] - game["left"]
    top = window["top"] - game["top"]
    right = game["left"] + game["width"] - (window["left"] + window["width"])
    bottom = game["top"] + game["height"] - (window["top"] + window["height"])
    horizontal = "left" if abs(left) <= abs(right) else "right"
    vertical = "top" if abs(top) <= abs(bottom) else "bottom"
    dx = left if horizontal == "left" else right
    dy = top if vertical == "top" else bottom
    return {
        "anchor": f"{vertical}_{horizontal}",
        "x_pct": round(max(0.0, dx) / max(1, game["width"]), 6),
        "y_pct": round(max(0.0, dy) / max(1, game["height"]), 6),
    }


def rect_at(position: Tuple[int, int], size: Tuple[int, int]) -> Rect:
    return {"left": int(position[0]), "top": int(position[1]), "width": int(size[0]), "height": int(size[1])}


def tk_geometry(position: Tuple[int, int]) -> str:
    """Tk screen offset, including monitors left/above the primary one."""
    return f"{int(position[0]):+d}{int(position[1]):+d}"


def intersects(a: Rect, b: Rect) -> bool:
    return not (a["left"] + a["width"] <= b["left"] or b["left"] + b["width"] <= a["left"]
                or a["top"] + a["height"] <= b["top"] or b["top"] + b["height"] <= a["top"])


def safe_position(game: Rect, size: Tuple[int, int], placement: Dict[str, object],
                  capture_rects: Iterable[Optional[Rect]]) -> Tuple[int, int]:
    """Keep a non-excludable overlay away from every captured rectangle.

    Usually the saved position is already safe.  Otherwise the four corners
    are tried with a two-percent inset, preserving the preferred corner first.
    """
    blocked = [r for r in capture_rects if r]
    preferred = str(placement.get("anchor") or "top_right")
    anchors = [preferred] + [a for a in ("top_right", "top_left", "bottom_right", "bottom_left") if a != preferred]
    for anchor in anchors:
        candidate = dict(placement, anchor=anchor)
        if anchor != preferred:
            candidate.update(x_pct=0.02, y_pct=0.04)
        point = position_for(game, size, candidate)
        if not any(intersects(rect_at(point, size), r) for r in blocked):
            return point
    # A pathological layout with capture rectangles in every corner: put the
    # plaque just outside the game instead of allowing local OCR to see it.
    return game["left"] + game["width"] + 8, game["top"]


_KEYS = {**{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
         **{str(i): 0x30 + i for i in range(10)},
         "CTRL": 0x11, "CONTROL": 0x11, "SHIFT": 0x10, "ALT": 0x12}


def parse_hotkey(text: object) -> Tuple[int, ...]:
    """A deliberately small, passive chord: modifiers plus one letter/digit."""
    parts = [p.upper() for p in re.split(r"\s*\+\s*", str(text or "")) if p]
    keys = tuple(_KEYS[p] for p in parts if p in _KEYS)
    return keys if keys and len(keys) == len(parts) else (_KEYS["CTRL"], _KEYS["SHIFT"], _KEYS["O"])


class PassiveHotkey:
    """Edge detector over GetAsyncKeyState; no RegisterHotKey and no hook."""
    def __init__(self, chord: object, key_down: Callable[[int], bool]) -> None:
        self.keys = parse_hotkey(chord)
        self.key_down = key_down
        self._was_down = False

    def poll(self) -> bool:
        down = all(self.key_down(k) for k in self.keys)
        pressed = down and not self._was_down
        self._was_down = down
        return pressed


class WindowsApi:
    """Thin ctypes wrapper. Construct only on Windows."""
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("the native overlay is Windows-only")
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
        self.user32.GetAncestor.restype = wintypes.HWND
        getter = getattr(self.user32, "GetWindowLongPtrW", self.user32.GetWindowLongW)
        setter = getattr(self.user32, "SetWindowLongPtrW", self.user32.SetWindowLongW)
        getter.argtypes = (wintypes.HWND, ctypes.c_int)
        getter.restype = ctypes.c_ssize_t
        setter.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
        setter.restype = ctypes.c_ssize_t
        self.user32.SetLayeredWindowAttributes.argtypes = (
            wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD)
        self.user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
        self.user32.SetWindowPos.argtypes = (
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT)
        self.user32.SetWindowPos.restype = wintypes.BOOL
        self.user32.GetDC.argtypes = (wintypes.HWND,)
        self.user32.GetDC.restype = wintypes.HDC
        self.user32.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
        self.user32.ReleaseDC.restype = ctypes.c_int
        self.user32.UpdateLayeredWindow.argtypes = (
            wintypes.HWND, wintypes.HDC, ctypes.c_void_p, ctypes.c_void_p, wintypes.HDC,
            ctypes.c_void_p, wintypes.COLORREF, ctypes.c_void_p, wintypes.DWORD)
        self.user32.UpdateLayeredWindow.restype = wintypes.BOOL
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = (
            wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
        self.user32.GetAsyncKeyState.restype = ctypes.c_short
        self.gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
        self.gdi32.DeleteObject.argtypes = (wintypes.HANDLE,)
        self.gdi32.DeleteObject.restype = wintypes.BOOL
        self.gdi32.CreateCompatibleDC.argtypes = (wintypes.HDC,)
        self.gdi32.CreateCompatibleDC.restype = wintypes.HDC
        self.gdi32.CreateDIBSection.argtypes = (
            wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE, wintypes.DWORD)
        self.gdi32.CreateDIBSection.restype = wintypes.HANDLE
        self.gdi32.SelectObject.argtypes = (wintypes.HDC, wintypes.HANDLE)
        self.gdi32.SelectObject.restype = wintypes.HANDLE
        self.gdi32.DeleteDC.argtypes = (wintypes.HDC,)
        self.gdi32.DeleteDC.restype = wintypes.BOOL
        affinity = getattr(self.user32, "SetWindowDisplayAffinity", None)
        if affinity is not None:
            affinity.argtypes = (wintypes.HWND, wintypes.DWORD)
            affinity.restype = wintypes.BOOL

    def top_level(self, hwnd: int) -> int:
        root = int(self.user32.GetAncestor(hwnd, 2) or 0)  # GA_ROOT
        return root or int(hwnd)

    def get_ex_style(self, hwnd: int) -> int:
        getter = getattr(self.user32, "GetWindowLongPtrW", self.user32.GetWindowLongW)
        return int(getter(hwnd, GWL_EXSTYLE))

    def set_ex_style(self, hwnd: int, style: int) -> None:
        setter = getattr(self.user32, "SetWindowLongPtrW", self.user32.SetWindowLongW)
        self.ctypes.set_last_error(0)
        result = setter(hwnd, GWL_EXSTYLE, style)
        error = self.ctypes.get_last_error()
        if not result and error:
            raise OSError(error, "SetWindowLongPtrW failed")

    def set_alpha(self, hwnd: int, alpha: int) -> None:
        if not self.user32.SetLayeredWindowAttributes(hwnd, 0, int(alpha), LWA_ALPHA):
            raise OSError(self.ctypes.get_last_error(), "SetLayeredWindowAttributes failed")

    def exclude_from_capture(self, hwnd: int) -> Tuple[bool, str]:
        fn = getattr(self.user32, "SetWindowDisplayAffinity", None)
        if fn is None:
            return False, "SetWindowDisplayAffinity is unavailable"
        self.ctypes.set_last_error(0)
        if fn(hwnd, WDA_EXCLUDEFROMCAPTURE):
            return True, ""
        return False, f"SetWindowDisplayAffinity failed ({self.ctypes.get_last_error()})"

    def set_topmost(self, hwnd: int) -> None:
        if not self.user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE):
            raise OSError(self.ctypes.get_last_error(), "SetWindowPos(HWND_TOPMOST) failed")

    def foreground(self) -> int:
        return int(self.user32.GetForegroundWindow() or 0)

    def same_process(self, first_hwnd: int, second_hwnd: int) -> bool:
        """Whether two live windows belong to the same process, without opening it."""
        if not first_hwnd or not second_hwnd:
            return False
        if int(first_hwnd) == int(second_hwnd):
            return True
        from ctypes import wintypes
        first_pid = wintypes.DWORD()
        second_pid = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(int(first_hwnd), self.ctypes.byref(first_pid))
        self.user32.GetWindowThreadProcessId(int(second_hwnd), self.ctypes.byref(second_pid))
        return bool(first_pid.value and first_pid.value == second_pid.value)

    def key_down(self, vk: int) -> bool:
        return bool(self.user32.GetAsyncKeyState(vk) & 0x8000)

    def update_rgba_window(self, hwnd: int, x: int, y: int, image: object,
                           opacity: float = 1.0) -> None:
        """Present a small premultiplied RGBA bitmap with native per-pixel Windows alpha."""
        ctypes = self.ctypes
        from ctypes import wintypes
        from PIL import Image, ImageChops

        class Size(ctypes.Structure):
            _fields_ = (("cx", wintypes.LONG), ("cy", wintypes.LONG))

        class BitmapInfoHeader(ctypes.Structure):
            _fields_ = (("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD))

        class BitmapInfo(ctypes.Structure):
            _fields_ = (("bmiHeader", BitmapInfoHeader), ("bmiColors", wintypes.DWORD * 3))

        class BlendFunction(ctypes.Structure):
            _fields_ = (("BlendOp", wintypes.BYTE), ("BlendFlags", wintypes.BYTE),
                        ("SourceConstantAlpha", wintypes.BYTE), ("AlphaFormat", wintypes.BYTE))

        rgba = image if getattr(image, "mode", None) == "RGBA" else (
            image.convert("RGBA") if hasattr(image, "convert") else Image.open(image).convert("RGBA"))
        cached = getattr(rgba, "_scsig_premultiplied_bgra", None)
        if cached is None:
            red, green, blue, alpha = rgba.split()
            premultiplied = Image.merge("RGBA", (
                ImageChops.multiply(red, alpha), ImageChops.multiply(green, alpha),
                ImageChops.multiply(blue, alpha), alpha))
            cached = (premultiplied.size, premultiplied.tobytes("raw", "BGRA"))
            setattr(rgba, "_scsig_premultiplied_bgra", cached)
        (width, height), pixels = cached

        screen_dc = self.user32.GetDC(0)
        memory_dc = self.gdi32.CreateCompatibleDC(screen_dc)
        info = BitmapInfo(BitmapInfoHeader(ctypes.sizeof(BitmapInfoHeader), width, -height, 1, 32,
                                           0, width * height * 4, 0, 0, 0, 0))
        bits = ctypes.c_void_p()
        bitmap = self.gdi32.CreateDIBSection(memory_dc, ctypes.byref(info), 0,
                                             ctypes.byref(bits), None, 0)
        if not bitmap or not bits.value:
            self.gdi32.DeleteDC(memory_dc)
            self.user32.ReleaseDC(0, screen_dc)
            raise OSError(ctypes.get_last_error(), "CreateDIBSection failed")
        previous = self.gdi32.SelectObject(memory_dc, bitmap)
        try:
            ctypes.memmove(bits.value, pixels, len(pixels))
            destination = wintypes.POINT(int(x), int(y))
            size = Size(width, height)
            source = wintypes.POINT(0, 0)
            blend = BlendFunction(0, 0, round(max(0.0, min(1.0, opacity)) * 255), 1)
            if not self.user32.UpdateLayeredWindow(hwnd, screen_dc, ctypes.byref(destination),
                                                   ctypes.byref(size), memory_dc, ctypes.byref(source),
                                                   0, ctypes.byref(blend), 2):  # ULW_ALPHA
                raise OSError(ctypes.get_last_error(), "UpdateLayeredWindow failed")
        finally:
            self.gdi32.SelectObject(memory_dc, previous)
            self.gdi32.DeleteObject(bitmap)
            self.gdi32.DeleteDC(memory_dc)
            self.user32.ReleaseDC(0, screen_dc)

@dataclass
class OverlayPolicy:
    """Applies and remembers the native policy for one top-level HWND."""
    api: object
    hwnd: int
    affinity_ok: bool = False
    warning: str = ""

    def apply(self, alpha: object, interactive: bool = False) -> bool:
        style = int(self.api.get_ex_style(self.hwnd))
        style |= WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        if interactive:
            style &= ~WS_EX_TRANSPARENT
        else:
            style |= WS_EX_TRANSPARENT
        self.api.set_ex_style(self.hwnd, style)
        self.api.set_alpha(self.hwnd, round(clamp_alpha(alpha) * 255))
        self.affinity_ok, self.warning = self.api.exclude_from_capture(self.hwnd)
        self.api.set_topmost(self.hwnd)
        return self.affinity_ok

    def set_interactive(self, interactive: bool) -> None:
        style = int(self.api.get_ex_style(self.hwnd))
        style = style & ~WS_EX_TRANSPARENT if interactive else style | WS_EX_TRANSPARENT
        self.api.set_ex_style(self.hwnd, style)


@dataclass
class ThreatPlaquePolicy:
    """Per-pixel RGBA window; its already-rendered bitmap keeps text and sloped edges smooth."""
    api: object
    hwnd: int
    affinity_ok: bool = False
    warning: str = ""

    def apply(self, opacity: float = 1.0) -> bool:
        style = int(self.api.get_ex_style(self.hwnd)) | PLAQUE_EX_STYLE | WS_EX_LAYERED
        self.api.set_ex_style(self.hwnd, style)
        self.affinity_ok, self.warning = self.api.exclude_from_capture(self.hwnd)
        self.api.set_topmost(self.hwnd)
        return self.affinity_ok


class ThreatFrameWindow:
    """One click-through, capture-excluded RGBA window for the complete warning."""
    def __init__(self, parent: object, api: object) -> None:
        import tkinter as tk

        self.window = tk.Toplevel(parent)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.configure(bg="#111820")
        self.window.attributes("-topmost", True)
        self.window.update_idletasks()
        # Everything is drawn into this one per-pixel-alpha surface.  Windows therefore has only
        # one HWND to accept or reject for capture exclusion; a frame can never be half protected.
        self.policy = ThreatPlaquePolicy(api, api.top_level(int(self.window.winfo_id())))
        self.policy.apply(THREAT_OPACITY)
        try:
            self.pixels_per_point = float(self.window.tk.call("tk", "scaling"))
        except (tk.TclError, TypeError, ValueError):
            self.pixels_per_point = 4.0 / 3.0
        self._draw_key: Optional[Tuple[object, ...]] = None
        self._frame_bitmap = None

    def hide(self) -> None:
        if self.window.state() != "withdrawn":
            self.window.withdraw()

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass

    def update(self, game: Rect, presentation: ThreatPresentation, accent: str,
               flashing_enabled: bool, now: float) -> None:
        geometry = (game["left"], game["top"], game["width"], game["height"])
        pulse = threat_pulse(now, presentation.flashes, flashing_enabled, presentation)
        auto_palette, auto_width = threat_level_style(presentation)
        palette = auto_palette if presentation.color == "auto" else threat_palette(presentation.color, accent)
        line_width = presentation.width or auto_width
        scale = threat_layout_scale(game["height"])
        # No time-dependent value in the key: a 5120x1440 RGBA frame is built once per warning state.
        key = (geometry, presentation, palette, line_width, round(scale, 3), round(self.pixels_per_point, 3))
        if key != self._draw_key:
            self._frame_bitmap = _threat_frame_bitmap(
                game["width"], game["height"], presentation, palette, line_width,
                scale, self.pixels_per_point)
            self._draw_key = key
        if self.window.state() == "withdrawn":
            self.window.deiconify()
            if not self.policy.apply(THREAT_OPACITY):
                self.window.withdraw()
                return
        if self._frame_bitmap is not None:
            self.policy.api.update_rgba_window(
                self.policy.hwnd, game["left"], game["top"], self._frame_bitmap, pulse)
        self.policy.api.set_topmost(self.policy.hwnd)


def threat_font_path(base: Optional[Path] = None) -> Optional[Path]:
    """The exact OFL Quicksand font used by the tablet; packaged builds keep it in shared/fonts."""
    if base is None:
        from .config import bundled_dir
        base = bundled_dir()
    candidates = (
        base / "shared" / "fonts" / "Quicksand-Variable.ttf",
        base / "ios" / "SCSignature" / "Fonts" / "Quicksand-Variable.ttf",
    )
    return next((path for path in candidates if path.is_file()), None)


def cyrillic_font_path(base: Optional[Path] = None) -> Optional[Path]:
    """Use the same Roboto fallback Android Compose selects for Quicksand's missing Cyrillic."""
    if base is None:
        from .config import bundled_dir
        base = bundled_dir()
    candidates = (
        base / "shared" / "fonts" / "Roboto-Android.ttf",
        base / "tools" / "fonts" / "Roboto-Android.ttf",
        base / "shared" / "fonts" / "Nunito-Variable.ttf",
        base / "tools" / "fonts" / "Nunito-Variable.ttf",
    )
    return next((path for path in candidates if path.is_file()), None)


def label_font_path(text: str, preferred: Optional[Path] = None) -> Optional[Path]:
    """Quicksand has no Cyrillic; mirror Android's system Roboto fallback."""
    if preferred is not None:
        return preferred
    if re.search(r"[\u0400-\u052f]", text):
        return cyrillic_font_path() or threat_font_path()
    return threat_font_path()


@lru_cache(maxsize=64)
def _threat_label_bitmap(word: str, points: int, color: str, background: str,
                         scale: float = 1.0, font_path: Optional[Path] = None,
                         pixels_per_point: float = 4.0 / 3.0, kind: str = "warning"):
    """Render the tablet's icon and label at 4x, then downsample once for clean PC pixels."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        path = label_font_path(word, font_path)
        if path is None:
            return None
        supersample = 8
        # Tk sizes are points. At the Windows baseline 96 dpi, 1 pt = 4/3 physical pixels.
        point_px = max(0.75, min(4.0, float(pixels_per_point)))
        dpi_scale = point_px / (4.0 / 3.0)
        font_px = max(10, round(float(points) * point_px))
        icon_px = max(22, round(34 * float(scale) * dpi_scale))
        gap_px = max(8, round(14 * float(scale) * dpi_scale))
        tracking_px = max(1, round(2.2 * point_px * float(scale)))
        font = ImageFont.truetype(str(path), font_px * supersample)
        try:
            font.set_variation_by_axes([900])  # Android uses FontWeight.Black for this annunciator
        except (AttributeError, OSError, ValueError):
            pass

        widths = [float(font.getlength(ch)) for ch in word]
        tracking = tracking_px * supersample
        text_width = round(sum(widths) + tracking * max(0, len(word) - 1))
        bbox = font.getbbox(word or "A")
        text_height = max(1, bbox[3] - bbox[1])
        icon = icon_px * supersample
        gap = gap_px * supersample
        width = max(1, icon + gap + text_width)
        height = max(icon, text_height)
        large = Image.new("RGB", (width, height), background)
        draw = ImageDraw.Draw(large)

        # The icon remains vector-like because it is rendered at the same supersampled scale as text.
        stroke = max(2 * supersample, round(icon * 0.08))
        if kind == "shld":
            shield = [(icon * 0.50, icon * 0.08), (icon * 0.86, icon * 0.23),
                      (icon * 0.80, icon * 0.66), (icon * 0.50, icon * 0.91),
                      (icon * 0.20, icon * 0.66), (icon * 0.14, icon * 0.23),
                      (icon * 0.50, icon * 0.08)]
            # A check means "OK". A solid silhouette instead carries the same warning colour as the frame.
            draw.polygon(shield, fill=color)
        elif kind == "hit":
            radius = icon * 0.23
            draw.ellipse([icon * 0.50 - radius, icon * 0.50 - radius,
                          icon * 0.50 + radius, icon * 0.50 + radius], outline=color, width=stroke)
            for x1, y1, x2, y2 in ((.50, .05, .50, .26), (.50, .74, .50, .95),
                                   (.05, .50, .26, .50), (.74, .50, .95, .50)):
                draw.line([(icon * x1, icon * y1), (icon * x2, icon * y2)], fill=color, width=stroke)
            dot = stroke * 0.8
            draw.ellipse([icon * .50 - dot, icon * .50 - dot,
                          icon * .50 + dot, icon * .50 + dot], fill=color)
        else:
            triangle = [(icon * 0.50, icon * 0.10), (icon * 0.92, icon * 0.86),
                        (icon * 0.08, icon * 0.86), (icon * 0.50, icon * 0.10)]
            draw.line(triangle, fill=color, width=stroke, joint="curve")
            bar_top, bar_bottom = icon * 0.36, icon * 0.62
            radius = stroke / 2.0
            draw.line([(icon * 0.50, bar_top), (icon * 0.50, bar_bottom)], fill=color, width=stroke)
            for cy in (bar_top, bar_bottom):
                draw.ellipse([icon * 0.50 - radius, cy - radius,
                              icon * 0.50 + radius, cy + radius], fill=color)
            dot_radius = stroke * 0.70
            dot_y = icon * 0.74
            draw.ellipse([icon * 0.50 - dot_radius, dot_y - dot_radius,
                          icon * 0.50 + dot_radius, dot_y + dot_radius], fill=color)

        x = float(icon + gap)
        text_y = (height - text_height) / 2.0 - bbox[1]
        for ch, advance in zip(word, widths):
            draw.text((x, text_y), ch, font=font, fill=color)
            x += advance + tracking
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        return large.resize((max(1, round(width / supersample)), max(1, round(height / supersample))),
                            resampling)
    except Exception:
        return None


@lru_cache(maxsize=128)
def _threat_plaque_bitmap(word: str, points: int, color: str, background: str, border_px: int,
                           scale: float = 1.0, pixels_per_point: float = 4.0 / 3.0,
                           content_color: Optional[str] = None, stripe_offset: int = 0,
                           kind: str = "warning"):
    """Build the complete plaque as one opaque image; Tk never redraws or scales its parts."""
    try:
        from PIL import Image, ImageDraw
        content = _threat_label_bitmap(word, points, content_color or color, background, scale,
                                       pixels_per_point=pixels_per_point, kind=kind)
        if content is None:
            return None
        dpi_scale = max(0.75, min(3.0, float(pixels_per_point) / (4.0 / 3.0)))
        pad_x = max(14, round(18 * scale * dpi_scale))
        pad_y = max(7, round(9 * scale * dpi_scale))
        width = max(round(320 * scale * dpi_scale), content.width + pad_x * 2)
        height = max(round(68 * scale * dpi_scale), content.height + pad_y * 2)
        plaque = Image.new("RGB", (width, height), background)
        draw = ImageDraw.Draw(plaque)
        bg_rgb = tuple(int(background[i:i + 2], 16) for i in (1, 3, 5))
        fg_rgb = tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
        stripe = tuple(round(bg + (fg - bg) * 0.24) for bg, fg in zip(bg_rgb, fg_rgb))
        spacing = 14
        band = 3
        offset = int(stripe_offset) % spacing
        for x in range(-height + offset, width + height, spacing):
            draw.polygon(((x, 0), (x + band, 0), (x - height + band, height),
                          (x - height, height)), fill=stripe)
        plaque.paste(content, ((width - content.width) // 2, (height - content.height) // 2))
        border = max(1, int(border_px))
        cut = max(18, round(height * 0.32))
        outline = ((0, 0), (width - 1, 0), (width - cut - 1, height - 1),
                   (cut, height - 1), (0, 0))
        # The bright diagonal is the part the eye catches. Draw it at 4x and downsample once;
        # the dark HWND region can remain integer-clipped without showing a red staircase.
        supersample = 4
        border_layer = Image.new("RGBA", (width * supersample, height * supersample), (0, 0, 0, 0))
        large_outline = tuple((x * supersample, y * supersample) for x, y in outline)
        ImageDraw.Draw(border_layer).line(large_outline, fill=color,
                                         width=border * supersample, joint="curve")
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        border_layer = border_layer.resize((width, height), resampling)
        plaque = Image.alpha_composite(plaque.convert("RGBA"), border_layer)
        mask_large = Image.new("L", (width * supersample, height * supersample), 0)
        polygon = tuple((x * supersample, y * supersample) for x, y in outline[:-1])
        ImageDraw.Draw(mask_large).polygon(polygon, fill=255)
        plaque.putalpha(mask_large.resize((width, height), resampling))
        return plaque
    except Exception:
        return None


def overlay_label_bitmap(text: str, points: int, color: str, background: str,
                         pixels_per_point: float = 4.0 / 3.0,
                         font_path: Optional[Path] = None):
    """The compact PC plaque in the tablet's Quicksand Bold, antialiased at 4x."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        path = label_font_path(text, font_path)
        if path is None:
            return None
        supersample = 4
        point_px = max(0.75, min(4.0, float(pixels_per_point)))
        font_px = max(10, round(float(points) * point_px))
        font = ImageFont.truetype(str(path), font_px * supersample)
        try:
            font.set_variation_by_axes([700])
        except (AttributeError, OSError, ValueError):
            pass
        tracking = max(1, round(1.2 * point_px)) * supersample
        widths = [float(font.getlength(ch)) for ch in text]
        bbox = font.getbbox(text or "A")
        text_height = max(1, bbox[3] - bbox[1])
        width = max(1, round(sum(widths) + tracking * max(0, len(text) - 1)))
        large = Image.new("RGB", (width, text_height), background)
        draw = ImageDraw.Draw(large)
        x = 0.0
        for ch, advance in zip(text, widths):
            draw.text((x, -bbox[1]), ch, font=font, fill=color)
            x += advance + tracking
        resampling = getattr(Image, "Resampling", Image).LANCZOS
        return large.resize((max(1, round(width / supersample)),
                             max(1, round(text_height / supersample))), resampling)
    except Exception:
        return None


def make_policy(tk_hwnd: int, alpha: object, api: Optional[object] = None) -> Optional[OverlayPolicy]:
    """Create/apply the Windows policy; return None on other operating systems."""
    if sys.platform != "win32" and api is None:
        return None
    native = api or WindowsApi()
    policy = OverlayPolicy(native, native.top_level(int(tk_hwnd)))
    policy.apply(alpha)
    return policy
