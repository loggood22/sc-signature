"""One key press through Windows SendInput (scan codes), and the foreground check.

press(keys): modifiers down, key down, hold ~65 ms, key up, modifiers up.
Exactly one down and one up per key: no repeats, no sequences.
"""
from __future__ import annotations

import sys
import time
from typing import Callable, List, Sequence, Tuple

HOLD_S = 0.065

# Set-1 scan codes; (code, extended)
SCAN = {
    **{c: (code, False) for c, code in zip("1234567890", range(0x02, 0x0C))},
    **{c: (code, False) for c, code in zip("qwertyuiop", range(0x10, 0x1A))},
    **{c: (code, False) for c, code in zip("asdfghjkl", range(0x1E, 0x27))},
    **{c: (code, False) for c, code in zip("zxcvbnm", range(0x2C, 0x33))},
    **{f"f{i}": (0x3A + i, False) for i in range(1, 11)}, "f11": (0x57, False), "f12": (0x58, False),
    "escape": (0x01, False), "minus": (0x0C, False), "equals": (0x0D, False), "backspace": (0x0E, False),
    "tab": (0x0F, False), "lbracket": (0x1A, False), "rbracket": (0x1B, False), "enter": (0x1C, False),
    "semicolon": (0x27, False), "apostrophe": (0x28, False), "grave": (0x29, False), "backslash": (0x2B, False),
    "comma": (0x33, False), "period": (0x34, False), "slash": (0x35, False), "space": (0x39, False),
    "capslock": (0x3A, False), "lshift": (0x2A, False), "rshift": (0x36, False), "lctrl": (0x1D, False),
    "rctrl": (0x1D, True), "lalt": (0x38, False), "ralt": (0x38, True),
    "insert": (0x52, True), "delete": (0x53, True), "home": (0x47, True), "end": (0x4F, True),
    "pgup": (0x49, True), "pgdn": (0x51, True), "up": (0x48, True), "down": (0x50, True),
    "left": (0x4B, True), "right": (0x4D, True),
    "np_0": (0x52, False), "np_1": (0x4F, False), "np_2": (0x50, False), "np_3": (0x51, False),
    "np_4": (0x4B, False), "np_5": (0x4C, False), "np_6": (0x4D, False), "np_7": (0x47, False),
    "np_8": (0x48, False), "np_9": (0x49, False), "np_add": (0x4E, False), "np_subtract": (0x4A, False),
    "np_multiply": (0x37, False), "np_divide": (0x35, True), "np_period": (0x53, False), "np_enter": (0x1C, True),
}
MOUSE_BUTTONS = {"mouse1", "mouse2", "mouse3", "mouse4", "mouse5"}
WHEEL = {"mwheel_up": 120, "mwheel_down": -120}


def supported(keys: Sequence[str]) -> bool:
    return bool(keys) and all(k in SCAN or k in MOUSE_BUTTONS or k in WHEEL for k in keys)


def plan(keys: Sequence[str]) -> List[Tuple[str, str]]:
    """The exact event list for one press: [("down", k)...] + hold + [("up", k)...] reversed.
    A wheel notch is a single event."""
    mods, main = list(keys[:-1]), keys[-1]
    ev = [("down", m) for m in mods]
    if main in WHEEL:
        ev.append(("wheel", main))
    else:
        ev += [("down", main), ("hold", ""), ("up", main)]
    ev += [("up", m) for m in reversed(mods)]
    return ev


def execute_plan(keys: Sequence[str], emit: Callable[[str, str], None],
                 sleep: Callable[[float], None] = time.sleep) -> None:
    """Execute one chord and release every key that went down, even if Windows rejects a later event."""
    held: List[str] = []
    try:
        for kind, key in plan(keys):
            if kind == "hold":
                sleep(HOLD_S)
            elif kind == "wheel":
                emit(kind, key)
            elif kind == "down":
                emit(kind, key)
                held.append(key)
            else:
                emit(kind, key)
                if key in held:
                    held.remove(key)
    finally:
        # A failed SendInput must not leave Alt/Ctrl/Shift or the main key logically held down.
        for key in reversed(held):
            try:
                emit("up", key)
            except Exception:
                pass


class RecordingSender:
    """For tests and non-Windows machines: records instead of sending."""
    def __init__(self) -> None:
        self.events: List[Tuple[str, str]] = []
        self.presses = 0

    def supports(self, keys) -> bool:
        return supported(keys)

    def press(self, keys) -> None:
        self.presses += 1
        self.events += plan(keys)


class WindowsSender:
    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        ULONG_PTR = ctypes.c_size_t

        class KEYBDINPUT(ctypes.Structure):
            _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]

        class _U(ctypes.Union):
            _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("pad", ctypes.c_byte * 32)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _U)]

        self.KEYBDINPUT, self.MOUSEINPUT, self.INPUT = KEYBDINPUT, MOUSEINPUT, INPUT
        self.user32 = ctypes.windll.user32

    def supports(self, keys) -> bool:
        return supported(keys)

    def _send(self, inp) -> None:
        n = self.user32.SendInput(1, self.ctypes.byref(inp), self.ctypes.sizeof(inp))
        if n != 1:
            raise OSError("SendInput was blocked")

    def _key(self, k: str, up: bool) -> None:
        code, ext = SCAN[k]
        flags = 0x0008 | (0x0002 if up else 0) | (0x0001 if ext else 0)   # SCANCODE | KEYUP | EXTENDED
        inp = self.INPUT(type=1)
        inp.u.ki = self.KEYBDINPUT(0, code, flags, 0, 0)
        self._send(inp)

    def _mouse(self, k: str, up: bool) -> None:
        flags = {"mouse1": (0x0002, 0x0004), "mouse2": (0x0008, 0x0010), "mouse3": (0x0020, 0x0040),
                 "mouse4": (0x0080, 0x0100), "mouse5": (0x0080, 0x0100)}[k][1 if up else 0]
        data = 1 if k == "mouse4" else 2 if k == "mouse5" else 0               # XBUTTON1 / XBUTTON2
        inp = self.INPUT(type=0)
        inp.u.mi = self.MOUSEINPUT(0, 0, data, flags, 0, 0)
        self._send(inp)

    def _wheel(self, k: str) -> None:
        inp = self.INPUT(type=0)
        inp.u.mi = self.MOUSEINPUT(0, 0, WHEEL[k] & 0xFFFFFFFF, 0x0800, 0, 0)
        self._send(inp)

    def press(self, keys) -> None:
        def emit(kind: str, key: str) -> None:
            if kind == "wheel":
                self._wheel(key)
            elif key in MOUSE_BUTTONS:
                self._mouse(key, kind == "up")
            else:
                self._key(key, kind == "up")
                if kind == "down" and key in ("lalt", "ralt", "lctrl", "rctrl", "lshift", "rshift"):
                    time.sleep(0.01)

        execute_plan(keys, emit)


_user32_obj = None
_foreground = {"hwnd": None, "result": False, "time": 0.0}
FOREGROUND_CACHE_S = 2.0


def _user32():
    """user32 with declared signatures, made once (ModeKeys asks ~60 times a second)."""
    global _user32_obj
    if _user32_obj is not None:
        return _user32_obj
    import ctypes
    from ctypes import wintypes
    # ctypes assumes ``int`` arguments/results when a Win32 signature is not declared.  That silently
    # truncates 64-bit HWND/HANDLE values on some PCs and used to make every tablet command look as if
    # Star Citizen was not active.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.argtypes = ()
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32_obj = user32
    return user32


def game_in_foreground(clock: Callable[[], float] = time.monotonic) -> bool:
    """True when the foreground window belongs to StarCitizen.exe (window owner's image name only).

    The answer for one foreground HWND is kept for FOREGROUND_CACHE_S: a window never changes its
    owning process, so only a new foreground window needs a new look-up."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = _user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        now = clock()
        if hwnd == _foreground["hwnd"] and now - _foreground["time"] < FOREGROUND_CACHE_S:
            return bool(_foreground["result"])
        pid = wintypes.DWORD()
        result = False
        if user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) and pid.value:
            import psutil
            result = psutil.Process(pid.value).name().lower() == "starcitizen.exe"
        _foreground.update(hwnd=hwnd, result=result, time=now)
        return result
    except Exception:
        return False


def foreground_owner() -> str:
    """Image name of the process that owns the foreground window (debug log only), or why it is unknown."""
    if sys.platform != "win32":
        return "not windows"
    try:
        import ctypes
        from ctypes import wintypes
        user32 = _user32()
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "no foreground window"
        pid = wintypes.DWORD()
        if not (user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) and pid.value):
            return "no owner pid"
        import psutil
        return psutil.Process(pid.value).name()
    except Exception as e:
        return f"error {type(e).__name__}"


def make_sender():
    return WindowsSender() if sys.platform == "win32" else RecordingSender()
