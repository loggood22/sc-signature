"""Screenshot of one rectangle of the screen (mss). Nothing else."""
from __future__ import annotations

import hashlib
import threading
from typing import Dict, Optional, Tuple

from PIL import Image

_local = threading.local()


def _mss():
    inst = getattr(_local, "mss", None)
    if inst is None:
        import mss  # imported lazily: tests and the matcher do not need it
        inst = mss.mss()
        _local.mss = inst
    return inst


def virtual_screen() -> Dict[str, int]:
    """Bounding box of all monitors (may start at negative coordinates)."""
    m = _mss().monitors[0]
    return {"left": m["left"], "top": m["top"], "width": m["width"], "height": m["height"]}


def monitors():
    """Where the HUD is: the Star Citizen window's client area when the game runs (windowed, borderless
    or full screen, any monitor, any Windows scaling), else the mss monitors. Same shape as mss's list:
    [0] = everything, [1] = the area the relative regions refer to."""
    mons = _mss().monitors
    g = game_rect()
    if g:
        return [mons[0], g] + list(mons[2:])
    return mons


_game_cache = {"t": 0.0, "rect": None, "window_rect": None, "hwnd": None}


def game_rect():
    """Client rectangle of the Star Citizen window in physical pixels, or None (cached ~2 s).

    22.11 20:10: FindWindow("Star Citizen") returned an 800x450 window while the game ran borderless at
    5120x1440 - every area (signature chip, HUD) was then cut from an 800x450 box in the middle of the
    screen and nothing was read. Now: every visible window of StarCitizen.exe (or titled "Star Citizen"),
    the largest client area wins; and a window much smaller than its monitor (< 60 % of its height) is not
    trusted - the monitor it sits on is read instead (the HUD is drawn by the screen height)."""
    import sys
    import time
    if sys.platform != "win32":
        return None
    now = time.monotonic()
    if now - _game_cache["t"] < 2.0:
        return _game_cache["rect"]
    _game_cache["t"] = now
    rect = None
    window_rect = None
    why = ""
    try:
        import ctypes
        from ctypes import wintypes
        import psutil
        user32 = ctypes.windll.user32
        pids = {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() == "starcitizen.exe"}
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(h, _):
            if not user32.IsWindowVisible(h) or user32.IsIconic(h):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(h, title, 256)
            if pid.value in pids or title.value == "Star Citizen":
                rr = wintypes.RECT()
                if user32.GetClientRect(h, ctypes.byref(rr)) and rr.right > 100 and rr.bottom > 100:
                    pt = wintypes.POINT(0, 0)
                    user32.ClientToScreen(h, ctypes.byref(pt))
                    found.append((rr.right * rr.bottom, int(h),
                                  {"left": pt.x, "top": pt.y, "width": rr.right, "height": rr.bottom}))
            return True
        user32.EnumWindows(each, 0)
        window_rect = pick_game_window([f[2] for f in found])
        rect, why = pick_game_rect([f[2] for f in found], _mss().monitors)
        hwnd = max(found, key=lambda f: f[0])[1] if found else None
    except Exception as e:
        rect, window_rect, hwnd, why = None, None, None, f"error {e}"
    if rect != _game_cache.get("rect") or why != _game_cache.get("why"):
        from . import journal
        journal.write(f"area {rect} ({why or 'game window'})")
    _game_cache["rect"], _game_cache["window_rect"] = rect, window_rect
    _game_cache["hwnd"], _game_cache["why"] = hwnd, why
    return rect


def game_window_rect() -> Optional[Dict[str, int]]:
    """Exact game client rectangle, even when OCR deliberately falls back to the whole monitor."""
    game_rect()
    return _game_cache.get("window_rect")


def game_hwnd() -> Optional[int]:
    """HWND used for the game rectangle, or None.

    The overlay compares this exact handle with GetForegroundWindow; no game
    process is opened and no title-only approximation is used for visibility.
    """
    game_rect()                    # refresh the shared, short-lived cache
    return _game_cache.get("hwnd")


def pick_game_rect(windows, monitors):
    """(rect, why) from the visible game windows' client rectangles: the largest; one much smaller than its
    monitor (< 60 % of the height) is not trusted and the monitor is read instead."""
    if not windows:
        return None, "no game window"
    rect = max(windows, key=lambda r: r["width"] * r["height"])
    cx, cy = rect["left"] + rect["width"] / 2, rect["top"] + rect["height"] / 2
    for m in monitors[1:]:
        if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
            if rect["height"] < 0.6 * m["height"]:
                return ({k: m[k] for k in ("left", "top", "width", "height")},
                        f"window {rect['width']}x{rect['height']} too small for its {m['width']}x{m['height']} monitor")
            break
    return rect, ""


def pick_game_window(windows):
    """Exact largest game client area; unlike OCR selection, never expands a small window to its monitor."""
    if not windows:
        return None
    return max(windows, key=lambda r: r["width"] * r["height"])


# the sizes the game is run at (closed set 22.11): 5120x1440 played live, the others checked on real game frames
TESTED = {(5120, 1440): "tested live", (3840, 1080): "real frames checked", (2560, 1440): "real frames checked",
          (1920, 1080): "real frames checked"}


def area_status() -> str:
    """For the tray: what area is read and how well that size is known."""
    g = game_rect()
    m = g or _mss().monitors[1]
    size = (int(m["width"]), int(m["height"]))
    src = "game window" if g else "monitor 1 (game window not found)"
    known = TESTED.get(size) or "not tested at this resolution"
    return f"Area {size[0]}x{size[1]} · {src} · {known}"


def resolve_region(cfg) -> Optional[Dict[str, int]]:
    """Absolute pixel rectangle to capture, from the config."""
    if valid_region(cfg.get("region") if hasattr(cfg, "get") else cfg["region"]):
        return cfg["region"]
    rel = cfg["region_rel"]
    return rel_to_abs(rel, monitors())


def signature_search_region(cfg) -> Optional[Dict[str, int]]:
    """A bounded central fallback for cockpits that place target signatures away from the usual HUD row.

    It intentionally is not the whole ultrawide monitor: target labels live in the central play area, while
    manufacturer instruments at the far sides generate many look-alike glyph rows.  Units are game-window
    height, like the normal region, so the same search works on 16:10, 16:9 and ultrawide windows.
    """
    rel = {"monitor": int((cfg.get("region_rel") or {}).get("monitor", 1)),
           "dx": -0.60, "dy": -0.35, "w": 1.20, "h": 0.70}
    return rel_to_abs(rel, monitors())


def rel_to_abs(rel: Dict, mons) -> Optional[Dict[str, int]]:
    """Region given relative to the monitor CENTRE in units of the monitor HEIGHT
    (the HUD scales with the screen height, so this holds for 16:9, 21:9 and 32:9)."""
    try:
        idx = int(rel.get("monitor", 1))
        m = mons[idx] if 0 < idx < len(mons) else mons[1]
        H = m["height"]
        cx = m["left"] + m["width"] / 2
        cy = m["top"] + H / 2
        return {"left": int(round(cx + rel["dx"] * H)), "top": int(round(cy + rel["dy"] * H)),
                "width": max(4, int(round(rel["w"] * H))), "height": max(4, int(round(rel["h"] * H)))}
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def abs_to_rel(region: Dict[str, int], mons) -> Dict:
    """Inverse of rel_to_abs, for the monitor that contains the rectangle's centre."""
    cx = region["left"] + region["width"] / 2
    cy = region["top"] + region["height"] / 2
    idx = 1
    for i, m in enumerate(mons[1:], start=1):
        if m["left"] <= cx < m["left"] + m["width"] and m["top"] <= cy < m["top"] + m["height"]:
            idx = i
            break
    m = mons[idx]
    H = m["height"]
    mx = m["left"] + m["width"] / 2
    my = m["top"] + H / 2
    return {"monitor": idx, "dx": round((region["left"] - mx) / H, 5), "dy": round((region["top"] - my) / H, 5),
            "w": round(region["width"] / H, 5), "h": round(region["height"] / H, 5)}


def grab(region: Dict[str, int]) -> Tuple[Image.Image, str]:
    """Return (image, digest). The digest lets the caller skip OCR on identical frames."""
    box = {k: int(region[k]) for k in ("left", "top", "width", "height")}
    shot = _mss().grab(box)
    raw = bytes(shot.bgra)
    img = Image.frombytes("RGB", shot.size, raw, "raw", "BGRX")
    return img, hashlib.blake2b(raw, digest_size=12).hexdigest()


def enable_dpi_awareness() -> None:
    """Windows: make Tk and mss use the same physical pixels (affects only this process)."""
    import sys
    if sys.platform != "win32":
        return
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # per-monitor aware
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def valid_region(region: Optional[Dict[str, int]]) -> bool:
    try:
        return bool(region) and int(region["width"]) >= 4 and int(region["height"]) >= 4
    except (KeyError, TypeError, ValueError):
        return False
