"""Full-screen, half-transparent rectangle picker (Tk)."""
from __future__ import annotations

import tkinter as tk

from .ui_style import ACCENT, BG, FG
from typing import Callable, Dict, Optional


def pick_region(root: tk.Tk, bounds: Dict[str, int],
                done: Callable[[Optional[Dict[str, int]]], None]) -> None:
    """Cover `bounds` (all monitors), let the user drag a rectangle, call done(region|None)."""
    top = tk.Toplevel(root)
    top.overrideredirect(True)
    left, topy, w, h = bounds["left"], bounds["top"], bounds["width"], bounds["height"]
    top.geometry(f"{w}x{h}{left:+d}{topy:+d}")
    top.attributes("-topmost", True)
    try:
        top.attributes("-alpha", 0.35)
    except tk.TclError:
        pass
    cv = tk.Canvas(top, bg=BG, highlightthickness=0, cursor="crosshair")
    cv.pack(fill="both", expand=True)
    cv.create_text(w // 2, 60, fill=FG, font=("Segoe UI", 18),
                   text="Drag a rectangle around the scanner's signature number  ·  Esc = cancel")
    state = {"x0": 0, "y0": 0, "rect": None}

    def finish(region):
        try:
            top.grab_release()
        except tk.TclError:
            pass
        top.destroy()
        done(region)

    def press(e):
        state["x0"], state["y0"] = e.x, e.y
        if state["rect"]:
            cv.delete(state["rect"])
        state["rect"] = cv.create_rectangle(e.x, e.y, e.x, e.y, outline=ACCENT, width=2)

    def drag(e):
        if state["rect"]:
            cv.coords(state["rect"], state["x0"], state["y0"], e.x, e.y)

    def release(e):
        x0, y0 = min(state["x0"], e.x), min(state["y0"], e.y)
        x1, y1 = max(state["x0"], e.x), max(state["y0"], e.y)
        if x1 - x0 < 6 or y1 - y0 < 6:
            return  # a click, not a drag: keep waiting
        finish({"left": left + x0, "top": topy + y0, "width": x1 - x0, "height": y1 - y0})

    cv.bind("<ButtonPress-1>", press)
    cv.bind("<B1-Motion>", drag)
    cv.bind("<ButtonRelease-1>", release)
    top.bind("<Escape>", lambda e: finish(None))
    top.focus_force()
    try:
        top.grab_set()
    except tk.TclError:
        pass
