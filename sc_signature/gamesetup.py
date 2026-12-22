"""Windows setup: find Star Citizen and add the one telemetry line.

What it reads, and nothing else:
* the RSI Launcher's own log (%APPDATA%\\rsilauncher\\logs\\log.log, log.old.log): only the folder paths
  in lines that name a Star Citizen folder. The launcher's settings file (launcher store.json) is
  encrypted and holds the login - it is never opened; neither is loginData.json in the game folder;
* whether <folder>\\StarCitizen\\<channel> holds the game's own files - Bin64\\StarCitizen.exe that is a real
  program (at least 1 MiB, starting with "MZ") or a Data.p4k of at least 1 MiB - in the usual places and a
  shallow search of the fixed drives (folder names only, a few levels deep). Empty placeholders (test or fake
  folders with a 0-byte StarCitizen.exe) are not a game and are never offered;
* <channel>\\USER.cfg, to see whether the telemetry line is there, and (5.0) the telemetry passphrase the program
  must send to the game. The passphrase is only ever read into memory to talk to the game on this PC; it is never
  shown, logged, saved elsewhere or sent to the tablet.

What it writes, and nothing else:
* in USER.cfg of each channel the person ticked: ONE line, `grpc.client.server.enabled = 1`, appended
  at the end (the file is created if there is none). A copy of the old file is kept next to it
  (USER.cfg.scsig-backup-<time>; uninstall deletes it again once the file is back exactly as it was). A line already there is left alone. A file that explicitly sets
  it to 0 is changed only after the person explicitly ticks that channel in the interactive setup; the new 1 is appended so uninstall can restore the original 0 byte for byte. Uninstall removes exactly the added line
  (or the file it created) and nothing else;
* 5.0 channels also need `server.game.telemetry.enabled = 1` and a passphrase. If USER.cfg has no
  `server.game.telemetry.passphrase`, ONE such line with a random passphrase (64 hex characters) is appended with
  the other lines and removed again on uninstall. A passphrase the person set is used as it is, never replaced;
* setup_state.json in the program's data folder: which files got the line, for the uninstaller.

The tablet connects to this PC, so the PC needs one inbound firewall rule (netguard.py: this program, its
port, remoteip=localsubnet). `--firewall add` adds it with one administrator prompt; the installer runs it
as a task ticked by default, and uninstall removes it again.

Test switch: SCSIG_GAME_SEARCH="D:\\SCFake;..." searches only those folders (no launcher log, no drive
scan). The same rule applies there: a fake folder counts only with a real-sized StarCitizen.exe or Data.p4k.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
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
TELEMETRY_5_LINES = (
    "grpc.client.server.enabled = 1",
    "grpc.client.server.port = 2942",
    "server.game.telemetry.enabled = 1",
)
# 5.0: "Passphrase that telemetry clients send as 'authorization: Bearer <passphrase>'. Up to 128 characters.
# When empty while Game Telemetry is on, the game generates one and saves it in the profile." (StarCitizen.exe 5.0)
PASS_KEY = "server.game.telemetry.passphrase"
PASS_MAX = 128
PASS_MASK = PASS_KEY + " = <generated>"     # what the state file records instead of the secret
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

    @property
    def version(self) -> str:
        try:
            return str(json.loads((self.channel_dir / "build_manifest.id").read_text(encoding="utf-8"))["Data"]["Version"])
        except (OSError, ValueError, KeyError, TypeError):
            return "unknown"

    @property
    def is_5(self) -> bool:
        return self.version.startswith("5.")


def select_channel(installs: Sequence[Install], selected: str = "Auto", process_paths: Optional[Sequence[Path]] = None) -> Optional[Install]:
    """Choose a configured channel, or in Auto the channel owning running StarCitizen.exe.

    process_paths is injectable for tests; production obtains executable paths only
    (never command lines, profiles, or launcher logs).
    """
    if selected and selected.lower() != "auto":
        return next((i for i in installs if i.channel == selected.upper()), None)
    if process_paths is None:
        process_paths = []
        try:
            import psutil  # type: ignore
            for p in psutil.process_iter(["name", "exe"]):
                if (p.info.get("name") or "").lower() == "starcitizen.exe" and p.info.get("exe"):
                    process_paths.append(Path(p.info["exe"]))
        except Exception:
            pass
    normal = {str(Path(p).resolve()).lower() for p in process_paths}
    for install in installs:
        if str((install.channel_dir / "Bin64" / "StarCitizen.exe").resolve()).lower() in normal:
            return install
    return next((i for i in installs if i.channel == "LIVE"), installs[0] if installs else None)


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

def _assignments(data: bytes, key: str = KEY, raw_value: bool = False) -> List[str]:
    """Values given to `key`, in order (a later line wins in the game).

    raw_value: keep the whole value (a passphrase may legitimately contain ';' or '--'); only surrounding
    blanks and one pair of matching quotes are removed."""
    out = []
    for raw in data.decode("utf-8", "replace").splitlines():
        line = raw.strip().lstrip("\ufeff")
        if not line or line.startswith((";", "--", "#", "//")):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip().lower() == key:
            if raw_value:
                v = v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                    v = v[1:-1]
                out.append(v)
            else:
                out.append(v.split(";")[0].split("--")[0].strip())
    return out


def passphrase_in(data: bytes) -> Optional[str]:
    """The passphrase USER.cfg gives the game (the last assignment wins), or None when there is none."""
    vals = _assignments(data, PASS_KEY, raw_value=True)
    value = vals[-1] if vals else ""
    return value or None


PROFILE_ATTRIBUTES = Path("user") / "client" / "0" / "Profiles" / "default" / "attributes.xml"
PROFILE_PASS_RX = re.compile(rb'<Attr\s+name="GameTelemetryPassphrase"\s+value="([^"]*)"', re.IGNORECASE)


def profile_passphrase(channel_dir: Path) -> Optional[str]:
    """LIVE 5.0.205 keeps the in-game setting in the profile (seen 19.12.2026): attributes.xml has
    <Attr name="GameTelemetryEnabled" value="1"/> and <Attr name="GameTelemetryPassphrase" value="..."/>.
    Only this one attribute is read; the file is never written."""
    try:
        m = PROFILE_PASS_RX.search((Path(channel_dir) / PROFILE_ATTRIBUTES).read_bytes())
    except OSError:
        return None
    if not m:
        return None
    import html
    value = html.unescape(m.group(1).decode("utf-8", "replace")).strip()
    return value or None


PROFILE_TRIGGER_RX = re.compile(rb'<Attr\s+name="GameTelemetryTriggerActions"\s+value="([^"]*)"', re.IGNORECASE)
CFG_TRIGGER_RX = re.compile(rb'^[ \t]*server\.game\.telemetry\.trigger\.actions\.enabled[ \t]*=[ \t]*"?([^"\r\n;]*)',
                            re.IGNORECASE | re.MULTILINE)


def trigger_actions_enabled(channel_dir: Path) -> Optional[bool]:
    """Whether the game lets telemetry clients trigger actions (LIVE 5.0.205, seen 19.12.2026): a separate in-game
    setting next to telemetry, kept in the profile as GameTelemetryTriggerActions (cvar
    server.game.telemetry.trigger.actions.enabled). While it is off the game answers every TriggerGameAction with
    FAILED and an empty message. USER.cfg wins when it sets the cvar; an absent profile attribute = off (the default).
    None = the profile cannot be read. Read only, never written."""
    directory = Path(channel_dir)
    try:
        m = CFG_TRIGGER_RX.search((directory / "USER.cfg").read_bytes())
        if m:
            return m.group(1).strip() not in (b"", b"0")
    except OSError:
        pass
    try:
        m = PROFILE_TRIGGER_RX.search((directory / PROFILE_ATTRIBUTES).read_bytes())
    except OSError:
        return None
    return bool(m) and m.group(1).strip() not in (b"", b"0")


def read_passphrase(user_cfg: Path) -> Optional[str]:
    """The telemetry passphrase of one channel, read fresh on every connection (the person or the game may change it):
    USER.cfg's server.game.telemetry.passphrase when it sets one, else the game's own profile setting."""
    try:
        explicit = passphrase_in(Path(user_cfg).read_bytes())
    except OSError:
        explicit = None
    return explicit or profile_passphrase(Path(user_cfg).parent)


def passphrase_state(user_cfg: Path) -> str:
    """'set' (USER.cfg) | 'profile' (the game's own setting) | 'absent' | 'nofile' | 'unreadable' - never the value."""
    try:
        data = Path(user_cfg).read_bytes()
    except FileNotFoundError:
        return "profile" if profile_passphrase(Path(user_cfg).parent) else "nofile"
    except OSError:
        return "unreadable"
    if passphrase_in(data):
        return "set"
    return "profile" if profile_passphrase(Path(user_cfg).parent) else "absent"


def new_passphrase() -> str:
    """64 hex characters: within the game's 128-character limit, never starts or ends with '-'."""
    return secrets.token_hex(32)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
    is5 = Install(channel_dir, channel_of(channel_dir) or "").is_5
    lines = TELEMETRY_5_LINES if is5 else (LINE,)
    st = grpc_state(path)
    existing = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    # A passphrase already set in the game (profile) is the one the game uses: never add a second one next to it.
    need_pass = is5 and passphrase_in(existing.encode("utf-8")) is None and profile_passphrase(channel_dir) is None
    if st == "on" and all(line in existing for line in lines) and not need_pass:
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
    # The record never holds the passphrase: the generated line is kept as PASS_MASK plus hashes, so the
    # uninstaller can still find and remove exactly what was added.
    secret_line = f"{PASS_KEY} = {new_passphrase()}" if need_pass else None
    written = list(lines) + ([secret_line] if secret_line else [])
    recorded = list(lines) + ([PASS_MASK] if secret_line else [])
    extra = {"pass_line_sha256": _sha(secret_line.encode("ascii"))} if secret_line else {}
    try:
        if st == "nofile":
            payload = ("\r\n".join(written) + "\r\n").encode("ascii")
            _write_atomic(path, payload)
            state.files[str(path)] = {"created": True, "line": LINE, "lines": recorded, "content_sha256": _sha(payload),
                                      "time": round(time.time()), **extra}
            state.save()
            return f"{path}: created with the one telemetry line"
        data = path.read_bytes()
        eol = _eol(data)
        suffix = (b"" if data.endswith(b"\n") or not data else eol) + b"".join(line.encode("ascii") + eol for line in written)
        backup = path.with_name(f"USER.cfg.scsig-backup-{time.strftime('%Y%m%d-%H%M%S')}")
        backup.write_bytes(data)
        _write_atomic(path, data + suffix)
        record = {"created": False, "line": LINE, "lines": recorded, "backup": str(backup), "time": round(time.time()), **extra}
        if secret_line:
            record.update({"suffix_sha256": _sha(suffix), "suffix_len": len(suffix)})
        else:
            record["suffix"] = suffix.decode("ascii")
        state.files[str(path)] = record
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
    suffix_len = int(rec.get("suffix_len") or 0)
    pass_sha = rec.get("pass_line_sha256")
    try:
        wanted = b"\n".join(x.encode("ascii") for x in rec.get("lines", [rec.get("line", LINE)])).strip()
        if rec.get("created") and ((rec.get("content_sha256") and _sha(data) == rec["content_sha256"])
                                   or (not pass_sha and data.replace(b"\r\n", b"\n").strip() == wanted)):
            path.unlink()
            result = f"{path}: removed the file SC Signature had created"
        elif suffix and data.endswith(suffix):
            _write_atomic(path, data[: -len(suffix)])
            result = f"{path}: removed the telemetry line"
        elif suffix_len and len(data) >= suffix_len and _sha(data[-suffix_len:]) == rec.get("suffix_sha256"):
            _write_atomic(path, data[:-suffix_len])
            result = f"{path}: removed the telemetry line"
        else:
            parts = data.splitlines(keepends=True)
            idx = [i for i, p in enumerate(parts) if p.rstrip(b"\r\n").strip() == line]
            if pass_sha:   # the generated passphrase line goes too, found by its hash, never by its key alone
                pidx = [i for i, p in enumerate(parts) if _sha(p.rstrip(b"\r\n").strip()) == pass_sha]
                if pidx:
                    del parts[pidx[-1]]
                    idx = [i for i, p in enumerate(parts) if p.rstrip(b"\r\n").strip() == line]
                    if not idx:
                        idx = [-1]
            if not idx:
                result = f"{path}: the line is not there any more - nothing changed"
            else:
                if idx[-1] >= 0:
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
