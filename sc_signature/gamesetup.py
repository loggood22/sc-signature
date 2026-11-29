"""Windows setup: find Star Citizen and add the one telemetry line.

What it reads, and nothing else:
* the RSI Launcher's own log (%APPDATA%\\rsilauncher\\logs\\log.log, log.old.log): only the folder paths
  in lines that name a Star Citizen folder. The launcher's settings file (launcher store.json) is
  encrypted and holds the login - it is never opened; neither is loginData.json in the game folder;
* whether <folder>\\StarCitizen\\<channel> holds the game's own files - Bin64\\StarCitizen.exe that is a real
  program (at least 1 MiB, starting with "MZ") or a Data.p4k of at least 1 MiB - in the usual places and a
  shallow search of the fixed drives (folder names only, a few levels deep). Empty placeholders (test or fake
  folders with a 0-byte StarCitizen.exe) are not a game and are never offered;
* <channel>\\USER.cfg, to see whether the telemetry line is there.

What it writes, and nothing else:
* in USER.cfg of each channel the person ticked: ONE line, `grpc.client.server.enabled = 1`, appended
  at the end (the file is created if there is none). A copy of the old file is kept next to it
  (USER.cfg.scsig-backup-<time>; uninstall deletes it again once the file is back exactly as it was). A line already there is left alone. A file that explicitly sets
  it to 0 is changed only after the person explicitly ticks that channel in the interactive setup; the new 1 is appended so uninstall can restore the original 0 byte for byte. Uninstall removes exactly the added line
  (or the file it created) and nothing else;
* setup_state.json in the program's data folder: which files got the line, for the uninstaller.

The tablet connects to this PC, so the PC needs one inbound firewall rule (netguard.py: this program, its
port, remoteip=localsubnet). `--firewall add` adds it with one administrator prompt; the installer runs it
as a task ticked by default, and uninstall removes it again.

Test switch: SCSIG_GAME_SEARCH="D:\\SCFake;..." searches only those folders (no launcher log, no drive
scan). The same rule applies there: a fake folder counts only with a real-sized StarCitizen.exe or Data.p4k.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set

CHANNELS = ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")
# The game's own files, not just their names: the real StarCitizen.exe is ~100 MB, Data.p4k ~100 GB. A test or
# leftover folder with an empty Bin64\StarCitizen.exe (owner 25.11: D:\SCFake shown as the game) is not a game.
MIN_GAME_FILE_BYTES = 1024 * 1024
KEY = "grpc.client.server.enabled"
LINE = "grpc.client.server.enabled = 1"
STATE_FILE = "setup_state.json"
MAX_LOG_BYTES = 16 * 1024 * 1024
SCAN_DEPTH = 3
SCAN_MAX_DIRS = 20000
SCAN_MAX_S = 8.0
SKIP_DIRS = {"windows", "$recycle.bin", "system volume information", "programdata", "recovery", "$windows.~bt",
             "$windows.~ws", "msocache", "perflogs", "appdata", "node_modules", ".git", "winsxs"}
# where the launcher (and people) usually put the library, relative to a drive root
USUAL = ("Program Files\\Roberts Space Industries", "Program Files (x86)\\Roberts Space Industries",
         "Roberts Space Industries", "Games\\Roberts Space Industries", "Games", "", "SC", "Games\\SC")
LOG_PATH_RX = re.compile(r"([A-Za-z]:(?:\\\\|\\|/)(?:[^\"\r\n()<>|*?:,]*?(?:\\\\|\\|/))?StarCitizen)(?=$|\\|/|\"|\)|\s|,)",
                         re.IGNORECASE)


@dataclass
class Install:
    channel_dir: Path
    channel: str
    sources: Set[str] = field(default_factory=set)    # launcher | usual | scan | manual

    @property
    def user_cfg(self) -> Path:
        return self.channel_dir / "USER.cfg"

    def as_dict(self) -> Dict:
        return {"path": str(self.channel_dir), "channel": self.channel, "sources": sorted(self.sources),
                "user_cfg": str(self.user_cfg), "telemetry": grpc_state(self.user_cfg)}


# ----------------------------------------------------------------------------- finding the game

def _real_file(path: Path, magic: bytes = b"") -> bool:
    try:
        if not path.is_file() or path.stat().st_size < MIN_GAME_FILE_BYTES:
            return False
        if magic:
            with open(path, "rb") as f:
                return f.read(len(magic)) == magic
        return True
    except OSError:
        return False


def has_game_files(channel_dir: Path) -> bool:
    """The channel holds the game itself: a real Bin64\\StarCitizen.exe (a Windows program, >= 1 MiB) or Data.p4k."""
    return (_real_file(channel_dir / "Bin64" / "StarCitizen.exe", b"MZ")
            or _real_file(channel_dir / "Data.p4k"))


def channel_of(path: Path) -> Optional[str]:
    """'LIVE' if path is ...\\StarCitizen\\LIVE with the game's own files in it (has_game_files)."""
    name = path.name.upper()
    if name in CHANNELS and has_game_files(path):
        return name
    return None


def channels_in(root: Path) -> List[Install]:
    """Channels of one ...\\StarCitizen folder (a channel folder itself is accepted too)."""
    out = []
    try:
        if channel_of(root):
            return [Install(root, channel_of(root))]
        for ch in CHANNELS:
            d = root / ch
            if channel_of(d):
                out.append(Install(d, ch))
    except OSError:
        pass
    return out


def launcher_logs() -> List[Path]:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return []
    base = Path(appdata) / "rsilauncher" / "logs"
    return [base / "log.log", base / "log.old.log"]


def roots_from_logs(logs: Iterable[Path]) -> List[Path]:
    """StarCitizen folders named in the launcher log lines (paths only; the rest of each line is dropped)."""
    seen: Dict[str, Path] = {}
    for p in logs:
        try:
            if not p.is_file():
                continue
            with open(p, "rb") as f:
                data = f.read(MAX_LOG_BYTES)
        except OSError:
            continue
        for line in data.decode("utf-8", "replace").splitlines():
            if "StarCitizen" not in line and "starcitizen" not in line.lower():
                continue
            for m in LOG_PATH_RX.finditer(line):
                raw = m.group(1).replace("\\\\", "\\").replace("/", "\\")
                seen.setdefault(raw.lower(), Path(raw))
    return list(seen.values())


def fixed_drives() -> List[str]:
    if sys.platform != "win32":
        return []
    import ctypes
    k = ctypes.windll.kernel32
    mask = k.GetLogicalDrives()
    out = []
    for i in range(26):
        if mask & (1 << i):
            d = f"{chr(65 + i)}:\\"
            if k.GetDriveTypeW(d) == 3:          # DRIVE_FIXED: no network, optical or removable drives
                out.append(d)
    return out


def shallow_scan(base: Path, depth: int = SCAN_DEPTH, budget: Optional[Dict] = None) -> List[Path]:
    """Folders named StarCitizen up to `depth` levels below `base` (names only, nothing is opened)."""
    budget = budget if budget is not None else {"dirs": SCAN_MAX_DIRS, "until": time.monotonic() + SCAN_MAX_S}
    found: List[Path] = []
    level = [base]
    for _ in range(depth + 1):
        nxt = []
        for d in level:
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if budget["dirs"] <= 0 or time.monotonic() > budget["until"]:
                            return found
                        try:
                            if not e.is_dir(follow_symlinks=False):
                                continue
                        except OSError:
                            continue
                        budget["dirs"] -= 1
                        low = e.name.lower()
                        if low == "starcitizen":
                            found.append(Path(e.path))
                        elif low not in SKIP_DIRS and not low.startswith("$") and not low.startswith("."):
                            nxt.append(Path(e.path))
            except OSError:
                continue
        level = nxt
    return found


def find_installs(roots: Optional[Sequence[Path]] = None, logs: Optional[Sequence[Path]] = None,
                  drives: Optional[Sequence[str]] = None, scan: bool = True) -> List[Install]:
    """Every channel with the game's own files (has_game_files). With `roots` given, only those are looked at."""
    env = os.environ.get("SCSIG_GAME_SEARCH")
    if roots is None and env:
        roots = [Path(x) for x in env.split(";") if x.strip()]
    found: Dict[str, Install] = {}

    def add(inst: Install, source: str) -> None:
        key = str(inst.channel_dir).lower()
        if key not in found:
            found[key] = inst
        found[key].sources.add(source)

    if roots is not None:
        for r in roots:
            r = Path(r)
            for inst in channels_in(r):
                add(inst, "manual")
            for sc in shallow_scan(r, depth=2) if r.is_dir() else []:
                for inst in channels_in(sc):
                    add(inst, "scan")
        return sorted(found.values(), key=lambda i: str(i.channel_dir).lower())

    for root in roots_from_logs(logs if logs is not None else launcher_logs()):
        for inst in channels_in(root):
            add(inst, "launcher")
    drives = list(drives) if drives is not None else fixed_drives()
    for d in drives:
        for rel in USUAL:
            for inst in channels_in(Path(d) / rel / "StarCitizen"):
                add(inst, "usual")
    if scan:
        budget = {"dirs": SCAN_MAX_DIRS, "until": time.monotonic() + SCAN_MAX_S}
        for d in drives:
            for sc in shallow_scan(Path(d), budget=budget):
                for inst in channels_in(sc):
                    add(inst, "scan")
    return sorted(found.values(), key=lambda i: str(i.channel_dir).lower())


# ----------------------------------------------------------------------------- USER.cfg

def _assignments(data: bytes) -> List[str]:
    """Values given to KEY, in order (a later line wins in the game)."""
    out = []
    for raw in data.decode("utf-8", "replace").splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith((";", "--", "#", "//")):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip().lower() == KEY:
            out.append(v.split(";")[0].split("--")[0].strip())
    return out


def grpc_state(user_cfg: Path) -> str:
    """'on' | 'off' | 'absent' (file without the line) | 'nofile'."""
    try:
        data = Path(user_cfg).read_bytes()
    except FileNotFoundError:
        return "nofile"
    except OSError:
        return "unreadable"
    vals = _assignments(data)
    if not vals:
        return "absent"
    return "on" if vals[-1] == "1" else "off"


def _eol(data: bytes) -> bytes:
    if b"\r\n" in data:
        return b"\r\n"
    if b"\n" in data:
        return b"\n"
    return b"\r\n"


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".scsig-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class SetupState:
    """What the setup changed, so that uninstall can undo exactly that."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault("user_cfg", {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def files(self) -> Dict[str, Dict]:
        return self.data["user_cfg"]


def enable(channel_dir: Path, state: SetupState, override_off: bool = False) -> str:
    """Add the telemetry line to <channel_dir>\\USER.cfg. Returns what happened, in words."""
    channel_dir = Path(channel_dir)
    if not channel_of(channel_dir):
        return f"skipped {channel_dir}: no Star Citizen there (Bin64\\StarCitizen.exe / Data.p4k)"
    path = channel_dir / "USER.cfg"
    st = grpc_state(path)
    if st == "on":
        return f"{path}: the line is already there - nothing changed"
    if st == "off" and not override_off:
        return f"{path}: it sets {KEY} = 0 - left as you wrote it (change it to 1 yourself to use telemetry)"
    if st == "unreadable":
        return f"{path}: cannot be read - nothing changed"
    # A previous SC Signature line can be followed by a later, user-written `= 0`.
    # Remove the recorded line first so replacing the state record below cannot orphan it.
    if st == "off" and str(path) in state.files:
        disable(path, state)
        st = grpc_state(path)
        if st == "unreadable":
            return f"{path}: cannot be read - nothing changed"
    try:
        if st == "nofile":
            _write_atomic(path, LINE.encode("ascii") + b"\r\n")
            state.files[str(path)] = {"created": True, "line": LINE, "time": round(time.time())}
            state.save()
            return f"{path}: created with the one telemetry line"
        data = path.read_bytes()
        eol = _eol(data)
        suffix = (b"" if data.endswith(b"\n") or not data else eol) + LINE.encode("ascii") + eol
        backup = path.with_name(f"USER.cfg.scsig-backup-{time.strftime('%Y%m%d-%H%M%S')}")
        backup.write_bytes(data)
        _write_atomic(path, data + suffix)
        state.files[str(path)] = {"created": False, "line": LINE, "suffix": suffix.decode("ascii"),
                                  "backup": str(backup), "time": round(time.time())}
        state.save()
        return f"{path}: added the telemetry line at the end (old file kept as {backup.name})"
    except OSError as e:
        return f"{path}: could not write ({e}) - nothing changed"


def disable(user_cfg: Path, state: SetupState) -> str:
    """Remove exactly what enable() added (the file it created, or the one line), nothing else."""
    path = Path(user_cfg)
    rec = state.files.get(str(path))
    if rec is None:
        return f"{path}: SC Signature did not add anything here"
    line = rec.get("line", LINE).encode("ascii")
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        state.files.pop(str(path), None)
        state.save()
        return f"{path}: already gone"
    except OSError as e:
        return f"{path}: cannot be read ({e}) - left as it is"
    suffix = rec.get("suffix", "").encode("ascii")
    try:
        if rec.get("created") and data.strip() == line:
            path.unlink()
            result = f"{path}: removed the file SC Signature had created"
        elif suffix and data.endswith(suffix):
            _write_atomic(path, data[: -len(suffix)])
            result = f"{path}: removed the telemetry line"
        else:
            parts = data.splitlines(keepends=True)
            idx = [i for i, p in enumerate(parts) if p.rstrip(b"\r\n").strip() == line]
            if not idx:
                result = f"{path}: the line is not there any more - nothing changed"
            else:
                del parts[idx[-1]]
                rest = b"".join(parts)
                if rec.get("created") and not rest.strip():
                    path.unlink()
                    result = f"{path}: removed the file SC Signature had created"
                else:
                    _write_atomic(path, rest)
                    result = f"{path}: removed the telemetry line (the rest of the file is as you left it)"
    except OSError as e:
        return f"{path}: could not write ({e}) - left as it is"
    # the backup made by enable(): redundant once the file is exactly as it was, so it goes too
    backup = Path(rec["backup"]) if rec.get("backup") else None
    try:
        if backup and backup.is_file() and path.is_file() and backup.read_bytes() == path.read_bytes():
            backup.unlink()
    except OSError:
        pass
    state.files.pop(str(path), None)
    state.save()
    return result


def disable_all(state: SetupState) -> List[str]:
    return [disable(Path(p), state) for p in list(state.files)]


def enable_client_telemetry(config=None) -> None:
    """The game-side USER.cfg switch and the bridge-side reader are both required."""
    if config is None:
        from .config import Config
        config = Config()
    config["telemetry"]["enabled"] = True
    config.save()


# ----------------------------------------------------------------------------- command line

def state_path() -> Path:
    from .config import data_dir
    return data_dir() / STATE_FILE


def main(argv: Sequence[str]) -> int:
    """--find-games | --enable-telemetry DIR... | --disable-telemetry [USER.cfg...] | --uninstall-cleanup |
    --firewall add|remove|status | --setup [--silent] [--channel DIR]...  (+ --report FILE: results as JSON)."""
    import argparse
    ap = argparse.ArgumentParser(prog="SCSignature --setup")
    ap.add_argument("--find-games", action="store_true")
    ap.add_argument("--enable-telemetry", nargs="+", metavar="CHANNEL_DIR")
    ap.add_argument("--disable-telemetry", nargs="*", metavar="USER_CFG")
    ap.add_argument("--uninstall-cleanup", action="store_true")
    ap.add_argument("--firewall", choices=["add", "remove", "status"])
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--silent", action="store_true")
    ap.add_argument("--installer", action="store_true", help=argparse.SUPPRESS)  # accepted for old installers
    ap.add_argument("--channel", action="append", default=[])
    ap.add_argument("--report")
    a, _ = ap.parse_known_args(list(argv))
    state = SetupState(state_path())
    report: Dict = {}
    if a.find_games:
        report["installs"] = [i.as_dict() for i in find_installs()]
    if a.enable_telemetry:
        report["enabled"] = [enable(Path(p), state) for p in a.enable_telemetry]
    if a.disable_telemetry is not None:
        report["disabled"] = ([disable(Path(p), state) for p in a.disable_telemetry] if a.disable_telemetry
                              else disable_all(state))
    if a.firewall:
        report["firewall"] = _firewall(a.firewall)
    if a.uninstall_cleanup:
        from . import netguard
        report["disabled"] = disable_all(state)
        report["firewall"] = _firewall("remove") if netguard.firewall_present() else "no rules"
    if a.setup:
        if a.silent:
            report["enabled"] = [enable(Path(p), state) for p in a.channel]
        else:
            from .setupui import run_setup_window
            from .config import Config
            from .i18n import resolve
            report["setup"] = run_setup_window(state, language=resolve(Config()["language"]))
    if a.report:
        Path(a.report).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    elif sys.stdout is not None:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def _firewall(what: str) -> str:
    from . import netguard
    from .config import Config
    exe = sys.executable
    port = int(Config()["lan"]["port"])
    if what == "status":
        return "rules in place" if netguard.firewall_present(exe, port) else "no rules"
    if what == "add":
        r = netguard.firewall_add(exe, port)
    else:
        r = netguard.firewall_remove()
    if r is True:
        return "done"
    if r is None:
        return "declined (no administrator rights given)"
    return "failed (" + netguard.last_elevation_detail() + ")"


SETUP_FLAGS = ("--find-games", "--enable-telemetry", "--disable-telemetry", "--uninstall-cleanup",
               "--firewall", "--setup")


def is_setup_call(argv: Sequence[str]) -> bool:
    return any(a in SETUP_FLAGS for a in argv)
