"""Diagnostics archive for a bug report, written only on the owner's request.

Nothing is sent anywhere - the owner decides whom to give the file. The text is scrubbed of anything that
could identify the user: absolute file paths, the home folder, user / computer names, the LAN PIN and IP
addresses. When Help improve is enabled, the archive also contains only the bounded signature-area
crops already listed in Settings; it never contains a full screenshot or a config dump.
"""
from __future__ import annotations

import ipaddress
import os
import platform
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Sequence

LOG_LINES = 100

PATH = "<path>"
USER = "<user>"
IP = "<ip>"
PIN = "<pin>"
# while scrubbing, replacements are held as sentinels without letters or digits, so a later rule (a short
# user name, say) cannot match inside an earlier replacement; they become the tokens above at the end
_S = {PATH: "\x00\x01\x00", USER: "\x00\x02\x00", IP: "\x00\x03\x00", PIN: "\x00\x04\x00"}

_WIN_PATH = re.compile(r"""(?<![\w])[A-Za-z]:[\\/](?:[^\\/\r\n"'<>|:*?]*[\\/])*[^\\/\s"'<>|:*?,;)\]]*""")
_UNC_PATH = re.compile(r"""\\\\[^\\/\s"'<>|]+(?:[\\/][^\\/\r\n"'<>|:*?]*)*""")
_POSIX_PATH = re.compile(r"""(?<![\w.:/\\~-])/(?:[\w.\-~@+]+/)+[\w.\-~@+]*""")
_TILDE_PATH = re.compile(r"""(?<![\w])~[\\/][^\s"'<>|]*""")
_IPV6_CAND = re.compile(r"""(?<![0-9A-Za-z:.])(?:[0-9A-Fa-f]{0,4}:){2,7}(?:(?:\d{1,3}\.){3}\d{1,3}|[0-9A-Fa-f]{0,4})"""
                        r"""(?:%[0-9A-Za-z]+)?(?![0-9A-Za-z:])""")
_IPV4 = re.compile(r"""(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d])""")
_PIN_WORD = re.compile(r"""(?i)\bpin\b(\W{0,3})\d+""")


def identifiers() -> List[str]:
    """This machine's user and computer names (read locally, only to remove them from the report)."""
    names = []
    try:
        names.append(os.getlogin())
    except Exception:
        pass
    for k in ("USERNAME", "USER", "LOGNAME", "COMPUTERNAME", "USERDOMAIN", "HOSTNAME"):
        names.append(os.environ.get(k, ""))
    try:
        node = platform.node()
        names += [node, node.split(".")[0]]
    except Exception:
        pass
    try:
        names.append(Path.home().name)
    except Exception:
        pass
    return [n for n in dict.fromkeys(n.strip() for n in names if n) if n]


def home_paths() -> List[str]:
    out = []
    try:
        out.append(str(Path.home()))
    except Exception:
        pass
    for k in ("USERPROFILE", "HOME"):
        if os.environ.get(k):
            out.append(os.environ[k])
    res = []
    for p in out:
        p = p.rstrip("\\/")
        if len(p) > 1:
            res += [p, p.replace("\\", "/"), p.replace("/", "\\")]
    return sorted(set(res), key=len, reverse=True)


def _ipv6(m: "re.Match") -> str:
    s = m.group(0)
    if "::" not in s and s.count(":") < 7:
        return s                            # 12:34:56 is a clock, not an address
    try:
        ipaddress.IPv6Address(s.split("%")[0])
    except ValueError:
        return s
    return _S[IP]


def scrub(text: str, private: Iterable[str] = ()) -> str:
    """Remove paths, home folder, user / computer names, IP addresses and the given private values.
    Values made of digits only (the PIN) are replaced where they stand as a whole number."""
    text = text.replace("\x00", "")
    for h in home_paths():
        text = re.sub(re.escape(h), _S[PATH], text, flags=re.I)
    for rx in (_UNC_PATH, _WIN_PATH, _TILDE_PATH, _POSIX_PATH):
        text = rx.sub(_S[PATH], text)
    text = _IPV6_CAND.sub(_ipv6, text)
    text = _IPV4.sub(_S[IP], text)
    text = _PIN_WORD.sub(lambda m: "PIN" + m.group(1) + _S[PIN], text)
    extra = [str(p).strip() for p in private if p is not None and str(p).strip()]
    for p in sorted(set(extra), key=len, reverse=True):
        if p.isdigit():
            text = re.sub(r"(?<!\d)" + re.escape(p) + r"(?!\d)", _S[PIN], text)
    names = [n for n in extra if not n.isdigit()] + identifiers()
    for n in sorted(set(names), key=len, reverse=True):
        if len(n) >= 3:
            text = re.sub(re.escape(n), _S[USER], text, flags=re.I)
        else:   # a very short name only as a whole word, not inside other words
            text = re.sub(r"(?<![0-9A-Za-z])" + re.escape(n) + r"(?![0-9A-Za-z])", _S[USER], text, flags=re.I)
    for token, sentinel in _S.items():
        text = text.replace(sentinel, token)
    return text


def tail(path: Path, n: int = LOG_LINES) -> List[str]:
    """Last n lines of a text file ([] when it is missing)."""
    try:
        with Path(path).open("r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return lines[-n:]


def clear_collected_data(roots: Iterable[Path]) -> int:
    """Delete only SC Signature journals and OCR crops from explicit data roots."""
    removed = 0
    for root in {Path(root) for root in roots}:
        logs = root / "logs"
        targets = [logs / "mode.log", logs / "mode.old.log", logs / "link.log", logs / "link.old.log",
                   logs / "commands.log", logs / "commands.old.log"]
        targets += [p for folder in ("unread", "unknown") for p in (logs / folder).glob("*.png")]
        for path in targets:
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def build_report(info: Dict[str, object], mode_log_lines: Sequence[str], private: Iterable[str] = (),
                 link_log_lines: Sequence[str] = ()) -> str:
    """One scrubbed text report with both the UI/mode journal and connection journal."""
    out = ["SC Signature diagnostics", ""]
    width = max((len(str(k)) for k in info), default=0)
    for k, v in info.items():
        if str(k).startswith("_"):
            continue
        if isinstance(v, bool):
            v = "yes" if v else "no"
        out.append(f"{str(k):<{width}}  {'' if v is None else v}")
    lines = [str(x).rstrip("\r\n") for x in mode_log_lines][-LOG_LINES:]
    out += ["", f"--- logs/mode.log (last {len(lines)} lines) ---"]
    out += lines if lines else ["(empty or missing)"]
    link_lines = [str(x).rstrip("\r\n") for x in link_log_lines][-LOG_LINES:]
    out += ["", f"--- logs/link.log (last {len(link_lines)} lines) ---"]
    out += link_lines if link_lines else ["(empty or missing)"]
    return scrub("\n".join(out) + "\n", private)


_PROFILE_LABELS = ("profile", "profiles", "профиль", "профили")
_PROFILE_NAMES = {
    "domain": "Domain", "domainauthenticated": "Domain", "домен": "Domain", "доменный": "Domain",
    "private": "Private", "частный": "Private",
    "public": "Public", "общий": "Public", "публичный": "Public",
}


def _profiles_from_netsh(text: str) -> List[str]:
    """Profile names from English or Russian `netsh ... show rule ... verbose` output."""
    found = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        label, value = line.split(":", 1)
        if not any(word in label.strip().casefold() for word in _PROFILE_LABELS):
            continue
        low = value.casefold()
        if any(word in low for word in ("all", "any", "все", "любой")):
            return ["Domain", "Private", "Public"]
        for word, canonical in _PROFILE_NAMES.items():
            if re.search(r"(?<![\w])" + re.escape(word) + r"(?![\w])", low) and canonical not in found:
                found.append(canonical)
    return found


def firewall_rule_status() -> Dict[str, object]:
    """Whether the current inbound rule exists and which Windows profiles it covers.

    `netsh ... show rule` is deliberately read-only and doesn't require administrator privileges.
    `present=None` means that this isn't Windows or the command itself couldn't be run.
    """
    if sys.platform != "win32":
        return {"present": None, "profiles": []}
    from .netguard import NO_WINDOW, RULE_TCP
    try:
        result = subprocess.run(
            ["netsh", "advfirewall", "firewall", "show", "rule", f"name={RULE_TCP}", "verbose"],
            capture_output=True, text=True, encoding="oem", errors="replace", timeout=10, creationflags=NO_WINDOW,
        )
    except Exception:
        return {"present": None, "profiles": []}
    if result.returncode != 0:
        return {"present": False, "profiles": []}
    return {"present": True, "profiles": _profiles_from_netsh((result.stdout or "") + "\n" + (result.stderr or ""))}


def firewall_rule_text(status: Dict[str, object]) -> str:
    present = status.get("present")
    if present is None:
        return "unknown"
    if not present:
        return "missing"
    profiles = status.get("profiles") or []
    return "present; profiles=" + (", ".join(str(x) for x in profiles) if profiles else "unknown")


def windows_network_profiles(addresses: Iterable[str]) -> str:
    """Unique Windows connection profiles for the listener's adapters, without putting IPs in the report."""
    if sys.platform != "win32":
        return "not Windows"
    from .netguard import network_category
    found = []
    for address in addresses:
        category = network_category(str(address))
        if category == "DomainAuthenticated":
            category = "Domain"
        if category and category not in found:
            found.append(category)
    return ", ".join(found) if found else "unknown"


def write_zip(path, report: str, failure_frames: Sequence[Path] = ()) -> Path:
    """Write the text report and existing OCR failure crops into a new zip; returns its path.

    The caller supplies the files explicitly.  Only PNGs from the scanner's ``unread`` and ``unknown``
    folders are accepted, and only their safe folder/file names enter the archive.
    """
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("diagnostics.txt", report.encode("utf-8"))
        for frame in failure_frames:
            frame = Path(frame)
            if frame.suffix.lower() != ".png" or frame.parent.name not in ("unread", "unknown"):
                continue
            try:
                z.write(frame, f"ocr-failures/{frame.parent.name}/{frame.name}")
            except OSError:
                continue
    os.replace(tmp, p)
    return p


def line_model_present() -> bool:
    """The retired specialist-panel line model is intentionally absent."""
    return False


def os_text() -> str:
    """OS name and version only - no machine or user names."""
    return f"{platform.system()} {platform.release()} ({platform.version()})"
