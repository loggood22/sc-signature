"""Screen region -> OCR -> stable number -> match. Runs in a background thread."""
from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from . import capture
from .matcher import CATEGORY_LABEL, Entry, MatchResult, describe, match, nearest

MODES = ("all",)
FAILURE_FOLDERS = ("unread", "unknown")
MAX_FAILURE_FRAMES = 75
AUTO_SEARCH_WAIT_S = 0.8
AUTO_SEARCH_PERIOD_S = 3.0
AUTO_SEARCH_BURST_S = 1.25


def auto_search_window(now: float, allowed: bool, last_pin_seen: float,
                       last_started: float, active_until: float, period: float = AUTO_SEARCH_PERIOD_S) -> Tuple[bool, float, float]:
    """Schedule short wide OCR bursts between reads of the cheap normal signature row.

    A burst is long enough for two confirming OCR reads, but it is never extended from inside
    itself.  That guarantees the normal low-cost area gets most of the scanner's time.
    """
    if not allowed:
        return False, last_started, 0.0
    if now < active_until:
        return True, last_started, active_until
    if now - last_pin_seen < AUTO_SEARCH_WAIT_S or now - last_started < period:
        return False, last_started, active_until
    return True, now, now + AUTO_SEARCH_BURST_S


def failure_frame_paths(base: Optional[Path] = None) -> List[Path]:
    """Only OCR failure PNGs; text connection/mode logs are deliberately not included."""
    if base is None:
        from .config import data_dir
        base = data_dir() / "logs"
    return [path for name in FAILURE_FOLDERS for path in (Path(base) / name).glob("*.png")]


def failure_frame_usage(base: Optional[Path] = None) -> Tuple[int, int]:
    paths = failure_frame_paths(base)
    total = 0
    for path in paths:
        try:
            total += path.stat().st_size
        except OSError:
            pass
    return len(paths), total


def prune_failure_frames(limit: int = MAX_FAILURE_FRAMES, base: Optional[Path] = None) -> None:
    if base is None:
        from .config import data_dir
        base = data_dir() / "logs"
    root = Path(base)
    for name in FAILURE_FOLDERS:
        files = sorted((root / name).glob("*.png"))
        stale = files[:-max(0, int(limit))] if limit else files
        for old in stale:
            try:
                old.unlink()
            except OSError:
                pass


def clear_failure_frames(base: Optional[Path] = None) -> int:
    removed = 0
    for path in failure_frame_paths(base):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def scan_context(mode: str, telemetry: Optional[Dict[str, Any]] = None,
                 hud: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Tuple[str, ...]], Tuple[str, ...], str]:
    """(allowed categories, preferred order, why) for one reading.

    In space there are no ROC or hand deposits. Context only orders plausible entries; every exact
    mathematical fit remains visible."""
    tel = telemetry or {}
    frames = tel.get("frames") or {}
    vstate = (frames.get("vehicle") or {}).get("state") or {}
    ins = (vstate.get("flight") or {}).get("instruments") or {}
    fresh = (tel.get("age") or {}).get("vehicle", 1e9) < 5
    in_space = bool(fresh and ins.get("in_space"))
    context = tel.get("context")
    allowed: Optional[Tuple[str, ...]] = ("ship", "debris") if in_space else None
    why = ["in space: no ROC / hand deposits"] if in_space else []
    if context == "on_foot":
        prefer = ("ground:hand", "ground", "debris")
        why.append("on foot")
    elif context == "vehicle":
        prefer = ("ground:roc", "ground", "ship")
        why.append("ground vehicle")
    else:
        prefer = ()
    return allowed, prefer, ", ".join(why)


class Stabilizer:
    """A number is accepted only after `need` identical reads in a row."""

    def __init__(self, need: int = 2) -> None:
        self.need = max(1, need)
        self._cand: Optional[int] = None
        self._n = 0
        self._misses = 0
        self.accepted: Optional[int] = None
        self._pin: Optional[Tuple[int, int, int]] = None

    def feed(self, value: Optional[int], pin: Optional[Tuple[int, int, int]] = None) -> Optional[int]:
        """Return a newly accepted value (different from the previous one), else None."""
        if value is None:
            # A semi-transparent chip can lose one OCR frame when bright ship geometry crosses a
            # digit. Keep the candidate through exactly one miss; a second miss still resets it.
            self._misses += 1
            if self._cand is None or self._misses > 1:
                self._cand, self._n, self._misses = None, 0, 0
            return None
        self._misses = 0
        if pin is not None and self._pin is not None:
            x, y, height = pin
            px, py, previous_height = self._pin
            if max(abs(x - px), abs(y - py)) > max(height, previous_height):
                self._cand, self._n, self.accepted = None, 0, None
        self._pin = pin
        if value == self._cand:
            self._n += 1
        else:
            self._cand, self._n = value, 1
        if self._n >= self.need and value != self.accepted:
            self.accepted = value
            return value
        return None

    @property
    def pending(self) -> bool:
        """Whether the current candidate still needs another confirming read."""
        return self._cand is not None and self._cand != self.accepted and self._n < self.need


def result_payload(res: MatchResult) -> Dict[str, Any]:
    """What the overlay, the web page and the iPad app show."""
    cands = []
    for c in res.candidates:
        cands.append({
            "name": c.entry.name,
            "count": c.count,
            "base": c.entry.base,
            "category": c.entry.category,
            "category_label": CATEGORY_LABEL.get(c.entry.category, c.entry.category),
            "exact": c.exact,
            "expected": c.expected,
            "note": c.entry.note,
            "detail": describe(c),
        })
    first = res.candidates[0] if res.candidates else None
    answer = ""
    if first is not None:
        answer = ("" if first.exact else "≈ ") + f"{first.entry.name} ×{first.count}"
    return {
        "value": res.value,
        "status": ("exact" if res.exact else "near") if res.found else "unknown",
        "headline": res.headline(),
        # The compact answer is part of the same scan response the tablet receives. The PC plaque reuses it.
        "answer": answer,
        "candidates": cands,
        "more": 0,
        "time": time.time(),
    }


class ScanHistory:
    def __init__(self, size: int = 10) -> None:
        self._items: Deque[Dict[str, Any]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def add(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            self._items.appendleft(payload)

    def items(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._items)


class ScanWorker:
    """Polls the region, publishes each newly accepted reading via `on_result`."""

    def __init__(self, cfg, table: List[Entry], reader_factory: Callable[[], Any],
                 on_result: Callable[[Dict[str, Any]], None],
                 on_status: Callable[[str], None] = lambda s: None) -> None:
        self.cfg = cfg
        self.table = table
        self.reader_factory = reader_factory
        self.on_result = on_result
        self.on_status = on_status
        self._stop = threading.Event()
        self._rescan = threading.Event()
        self.last_text = ""
        diagnostics = cfg.get("diagnostics", {}) or {}
        self.save_failures = bool(diagnostics.get("help_improve", False))
        prune_failure_frames()

    def start(self) -> None:
        threading.Thread(target=self._run, name="scanner", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def reset(self) -> None:
        """Region or mode changed: re-evaluate from scratch."""
        self._rescan.set()

    # With explicit consent, failures are kept in the data folder to improve the reader (signature area only):
    #   logs/unread/<time>.png   the pin chip is there but its number was not read (at most one per UNREAD_EVERY_S)
    #   logs/unknown/<time>-<N>.png   a number was read that the table cannot decode (once per number)
    UNREAD_EVERY_S = 2.0
    KEEP_FILES = MAX_FAILURE_FRAMES  # per folder; about 20-25 MB total for 1440p signature crops

    def _keep(self, folder: str, img, name: str) -> None:
        if not self.save_failures:
            return
        try:
            from .config import data_dir
            d = data_dir() / "logs" / folder
            d.mkdir(parents=True, exist_ok=True)
            img.save(d / name)
            files = sorted(d.glob("*.png"))
            for old in files[:-self.KEEP_FILES]:
                old.unlink()
        except Exception:
            pass

    # set by the app: called on every read of a scan chip (the same number too) - the player is scanning
    on_seen: Optional[Callable[[int], None]] = None

    # set by the app: () -> (telemetry snapshot, reserved context); none = no context
    context_source: Optional[Callable[[], Tuple[Optional[Dict], Optional[Dict]]]] = None

    def evaluate(self, value: int) -> Dict[str, Any]:
        tel, hud = self.context_source() if self.context_source else (None, None)
        allowed, prefer, why = scan_context(self.cfg["mode"], tel, hud)
        res = match(value, self.table, max_count=int(self.cfg["max_count"]),
                    near_tolerance_pct=float(self.cfg["near_tolerance_pct"]),
                    categories=allowed, prefer=prefer)
        out = result_payload(res)
        out["context"] = why
        if not res.found:
            out["nearest"] = nearest(value, self.table, max_count=int(self.cfg["max_count"]), categories=allowed)
        return out

    def _run(self) -> None:
        try:
            reader = self.reader_factory()
        except Exception as e:
            self.on_status(f"OCR unavailable: {e}")
            return
        self.on_status(f"OCR: {reader.engine_name}")
        stab = Stabilizer(max(2, int(self.cfg["stable_reads"])))
        last_digest = last_value = None
        last_heartbeat = float("-inf")
        last_region = None
        first_seen = None          # when the candidate now being confirmed was first read
        last_unread = 0.0
        undecoded = set()
        wide_search_until = 0.0
        last_wide_search = float("-inf")
        last_pin_seen = time.time()       # first try the normal row before expanding the search
        from . import journal
        while not self._stop.is_set():
            t0 = time.time()
            fast = False
            if self._rescan.is_set():
                self._rescan.clear()
                stab = Stabilizer(max(2, int(self.cfg["stable_reads"])))
                last_digest = last_value = None
            # A target chip is attached to the target, not to one universal cockpit coordinate.  The normal
            # row stays the cheap fast path. After it has shown no pin chip, briefly scan a
            # bounded central play area; consecutive reads there still go through the same
            # stabilizer, so one accidental HUD look-alike can never become an answer.
            context_hud = tel = None
            if self.context_source:
                try:
                    tel, context_hud = self.context_source()
                except Exception:
                    pass
            known_scan = False
            may_search = hasattr(reader, "last_chips") and bool(self.cfg.get("auto_find_signature", True)) and (
                (tel or {}).get("context") not in ("on_foot", "eva", "dead", "downed", "turret")
                and capture.game_rect() is not None)
            wide_search, last_wide_search, wide_search_until = auto_search_window(
                t0, may_search, last_pin_seen, last_wide_search, wide_search_until,
                AUTO_SEARCH_PERIOD_S if known_scan else 9.0)
            try:
                region = capture.signature_search_region(self.cfg) if wide_search else capture.resolve_region(self.cfg)
            except Exception:
                region = None
            if region != last_region:
                last_digest = last_value = None
                journal.write(f"signature {'search ' if wide_search else ''}area {region}")
                last_region = region
            if capture.valid_region(region):
                try:
                    img, digest = capture.grab(region)
                    # A new value needs two identical OCR reads, not two visually different frames.
                    # The HUD often stays pixel-for-pixel still after the first read; skipping that
                    # frame here used to leave the candidate pending until something on screen moved.
                    if digest != last_digest or stab.pending:
                        t_read = time.time()
                        value = reader.read(img)
                        last_digest, last_value = digest, value
                        self.last_text = reader.last_text
                        if any(c.icon == "pin" for c in getattr(reader, "last_chips", [])):
                            last_pin_seen = t0
                        how = getattr(reader, "last_info", {}).get("how")
                        if value is not None:
                            journal.write(f"signature read {value} ({how}, {1000 * (time.time() - t_read):.0f} ms)")
                            if value != stab.accepted and value != stab._cand:
                                first_seen = t0
                            # a new number: confirm it with a second read right away (<= 0.5 s to the device)
                            fast = value != stab.accepted
                        if value is None:
                            info = getattr(reader, "last_info", {})
                            pin = [c for c in getattr(reader, "last_chips", []) if c.icon == "pin"]
                            if pin and not wide_search and time.time() - last_unread >= self.UNREAD_EVERY_S:
                                last_unread = time.time()
                                stamp = time.strftime("%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
                                journal.write(f"signature unread ({info.get('how')}: "
                                              + "; ".join(f"{k}={v}" for k, v in pin[0].info.items())[:300]
                                              + f") -> logs/unread/{stamp}.png")
                                self._keep("unread", img, f"{stamp}.png")
                            if info.get("how") == "no-scan-chip":
                                chips = getattr(reader, "last_chips", [])
                                self.on_status("no scan chip (pin) \u2014 seen: " + ", ".join(
                                    f"{c.icon.upper()} {c.value}" for c in chips))
                            elif info.get("how") in ("ambiguous", "weak") and info.get("candidates"):
                                self.on_status("unclear reading: " + " or ".join(str(c) for c in info["candidates"])
                                               + " \u2014 check the number")
                        pin_box = getattr(reader, "last_info", {}).get("pin_box")
                        pin = None
                        if value is not None and pin_box:
                            left, top, right, bottom = pin_box
                            pin = (region["left"] + (left + right) // 2, region["top"] + (top + bottom) // 2,
                                   bottom - top)
                        new = stab.feed(value, pin)
                        fast = fast or stab.pending
                        if new is not None:
                            journal.write(f"signature accepted {new} after {time.time() - (first_seen or t0):.2f} s")
                            payload = self.evaluate(new)
                            if payload.get("status") == "unknown":
                                near = ", ".join(f"{c['name']} ×{c['count']} = {c['expected']}"
                                                 for c in payload.get("nearest") or [])
                                journal.write(f"signature undecoded {new}" + (f" (nearest: {near})" if near else ""))
                                if new not in undecoded:
                                    undecoded.add(new)
                                    self._keep("unknown", img, time.strftime("%H%M%S") + f"-{new}.png")
                            # "repaired" = one commonly confused digit was corrected to fit the table
                            payload["read_how"] = getattr(reader, "last_info", {}).get("how")
                            chips = getattr(reader, "last_chips", None)
                            if chips:
                                payload["chips"] = [c.as_dict() for c in chips]
                            self.on_result(payload)
                    # Reuse a read only for identical pixels just captured in this very region.
                    # Misses, moved regions and failed grabs never keep an old card alive.
                    if last_value is not None and last_value == stab.accepted and hasattr(reader, "last_chips"):
                        last_pin_seen = t0
                        if self.on_seen and t0 - last_heartbeat >= 0.75:
                            self.on_seen(last_value)
                            last_heartbeat = t0
                    elif last_value is None and stab.accepted is not None and t0 - last_pin_seen > 2.0:
                        stab = Stabilizer(stab.need)
                except Exception as e:  # keep running: a bad frame must not kill the loop
                    self.on_status(f"capture/OCR error: {e}")
            dt = (0.1 if fast else float(self.cfg["interval_s"])) - (time.time() - t0)
            self._stop.wait(max(0.03, dt))


class DemoScans:
    """Feeds example readings every few seconds (no screen, no OCR)."""

    # 14000 is the owner's regression case: it must appear as "Обломки ×7" in the compact plaque.
    SAMPLES = (10755, 14000, 8570, 6340, 8000, 3170, 12345, 19425, 12000)

    def __init__(self, worker_eval: Callable[[int], Dict[str, Any]],
                 on_result: Callable[[Dict[str, Any]], None], period_s: float = 4.0) -> None:
        self.eval = worker_eval
        self.on_result = on_result
        self.period = period_s
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="scan-demo", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        i = 0
        while not self._stop.is_set():
            self.on_result(self.eval(self.SAMPLES[i % len(self.SAMPLES)]))
            i += 1
            self._stop.wait(self.period)
