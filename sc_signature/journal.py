"""Opt-in mode-decision journal. Disabled until Help improve is enabled in Settings."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

_lock = threading.Lock()
LIMIT = 1_000_000
_path: Optional[Path] = None
enabled = False          # the app turns it on (tests and tools do not write it)


def path() -> Path:
    global _path
    if _path is None:
        from .config import data_dir
        _path = data_dir() / "logs" / "mode.log"
    return _path


def write(text: str) -> None:
    if not enabled:
        return
    try:
        p = path()
        with _lock:
            p.parent.mkdir(exist_ok=True)
            if p.exists() and p.stat().st_size > LIMIT:
                p.replace(p.with_suffix(".old.log"))
            with p.open("a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d} {text}\n")
    except Exception:
        pass
