"""Command log on disk (debug aid): every tap from a device and what became of it.

One JSON line per event in <data_dir>/logs/commands.log, rotated at 1 MB. It carries action names,
refusal reasons, the game's own status and message, which window was in front (process image name
only) and the device's display name - never the telemetry passphrase, tokens, addresses or paths."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

_lock = threading.Lock()
LIMIT = 1_000_000
_path: Optional[Path] = None
enabled = False   # the app turns it on (tests and tools do not write it)


def path() -> Path:
    global _path
    if _path is None:
        from .config import data_dir
        _path = data_dir() / "logs" / "commands.log"
    return _path


def write(kind: str, **fields: Any) -> None:
    if not enabled:
        return
    try:
        entry: Dict[str, Any] = {"t": time.strftime("%Y-%m-%d %H:%M:%S") + f".{int(time.time() * 1000) % 1000:03d}",
                                 "kind": kind}
        entry.update(fields)
        p = path()
        with _lock:
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.exists() and p.stat().st_size > LIMIT:
                p.replace(p.with_suffix(".old.log"))
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass
