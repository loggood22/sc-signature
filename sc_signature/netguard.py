"""Windows guards around the device link: firewall rules and one running copy.

* Windows' Public / Private / Domain category is deliberately not an access-control boundary. Pairing,
  TLS certificate pinning and the per-device token protect the link on every network profile.
* The tablet connects to the PC, so the installer adds one inbound rule (a task ticked by default): only
  this program's TCP listening port, local-subnet peers, every profile. Updating or uninstalling also
  removes the three rule names used by older versions.
* single_instance: a named mutex, so two copies never fight over the port (the installer also uses
  it to close the program before an update or uninstall). A copy started from ANOTHER folder (an old
  portable unpack) is closed so this one runs; the same program started twice stays one copy.
* remove_stale_autostart: HKCU Run values that start SCSignature.exe from another folder are removed;
  the only autostart is the one this program's installer writes.
"""
from __future__ import annotations

import base64
import ipaddress
import os
import subprocess
import sys
from typing import List, Optional

RULE_TCP = "SC Signature - devices"
LEGACY_RULES = (
    "SC Signature - devices (private networks)",
    "SC Signature - discovery (private networks)",
    "SC Signature - block on public networks",
)
RULES = (RULE_TCP, *LEGACY_RULES)
MUTEX_NAME = "SCSignatureSingleInstance"
NO_WINDOW = 0x08000000
_last_elevation_detail = "not attempted"


def network_category(host: str) -> Optional[str]:
    """'Public' / 'Private' / 'DomainAuthenticated' for the interface with this address; None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        ip = str(ipaddress.ip_address(host))          # an address only: nothing else reaches the command line
    except ValueError:
        return None
    if ipaddress.ip_address(ip).is_loopback:
        return None
    ps = (f"$a = Get-NetIPAddress -IPAddress '{ip}' -ErrorAction Stop | Select-Object -First 1; "
          "(Get-NetConnectionProfile -InterfaceIndex $a.InterfaceIndex -ErrorAction Stop).NetworkCategory")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                             capture_output=True, text=True, errors="replace", timeout=8,
                             creationflags=NO_WINDOW).stdout
    except Exception:
        return None
    word = (out or "").strip().splitlines()[-1].strip() if (out or "").strip() else ""
    return word or None


def public_network_refusal(host: str) -> Optional[str]:
    """Kept for compatibility: Windows network profiles never disable the paired device link."""
    return None


# ----------------------------------------------------------------------------- firewall

def _q(s: str) -> str:
    return '"' + s.replace('"', "") + '"'


def firewall_add_commands(exe: str, port: int) -> List[str]:
    """netsh lines; each rule is deleted first, so running it twice leaves exactly one copy."""
    port = int(port)
    prog = _q(exe)
    lines = [f"netsh advfirewall firewall delete rule name={_q(r)}" for r in RULES]
    lines.append(
        f"netsh advfirewall firewall add rule name={_q(RULE_TCP)} dir=in action=allow program={prog} enable=yes "
        f"profile=any protocol=TCP localport={port} remoteip=localsubnet"
    )
    return lines


def firewall_remove_commands() -> List[str]:
    return [f"netsh advfirewall firewall delete rule name={_q(r)}" for r in RULES]


def firewall_present(exe: Optional[str] = None, port: Optional[int] = None) -> bool:
    """Read firewall state without elevation.

    ``netsh show rule`` exits with code 0 even when a localized Windows prints "no rule matches".
    Query the firewall object model instead and use a language-independent marker. With ``exe`` and
    ``port``, require exactly one current rule with the complete least-privilege shape; without them,
    any current/legacy rule counts so uninstall can clean it up.
    """
    if sys.platform != "win32":
        return False
    try:
        rules = (RULE_TCP,) if exe is not None and port is not None else RULES
        for rule in rules:
            literal = rule.replace("'", "''")
            if exe is None or port is None:
                command = (f"$r = @(Get-NetFirewallRule -DisplayName '{literal}' -ErrorAction SilentlyContinue); "
                           "if ($r.Count -gt 0) { [Console]::Write('SCSIG_RULE_PRESENT') }")
            else:
                program = str(exe).replace("'", "''")
                expected_port = int(port)
                command = (
                    f"$r = @(Get-NetFirewallRule -DisplayName '{literal}' -ErrorAction SilentlyContinue); "
                    "$ok = 0; foreach ($rule in $r) { "
                    "$pf = @(Get-NetFirewallPortFilter -AssociatedNetFirewallRule $rule -ErrorAction SilentlyContinue); "
                    "$af = @(Get-NetFirewallApplicationFilter -AssociatedNetFirewallRule $rule -ErrorAction SilentlyContinue); "
                    "$rf = @(Get-NetFirewallAddressFilter -AssociatedNetFirewallRule $rule -ErrorAction SilentlyContinue); "
                    "if ([string]$rule.Enabled -eq 'True' -and [string]$rule.Direction -eq 'Inbound' -and "
                    "[string]$rule.Action -eq 'Allow' -and [string]$rule.Profile -eq 'Any' -and "
                    "$pf.Count -eq 1 -and [string]$pf[0].Protocol -in @('TCP','6') -and "
                    f"[string]$pf[0].LocalPort -eq '{expected_port}' -and $af.Count -eq 1 -and "
                    f"[string]$af[0].Program -ieq '{program}' -and $rf.Count -eq 1 -and "
                    "$rf[0].RemoteAddress -contains 'LocalSubnet') { $ok++ } }; "
                    "if ($r.Count -eq 1 -and $ok -eq 1) { [Console]::Write('SCSIG_RULE_PRESENT') }"
                )
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                               capture_output=True, text=True, errors="replace", timeout=10,
                               creationflags=NO_WINDOW)
            if r.returncode == 0 and "SCSIG_RULE_PRESENT" in (r.stdout or ""):
                return True
        return False
    except Exception:
        return False


def open_setup_elevated() -> bool:
    """Open this program's ``--setup`` window as administrator (the user must accept UAC)."""
    if sys.platform != "win32":
        return False
    import ctypes
    from .config import app_dir

    params = "--setup" if getattr(sys, "frozen", False) else "-m sc_signature --setup"
    try:
        ctypes.windll.shell32.ShellExecuteW.restype = ctypes.c_void_p
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, params, str(app_dir()), 1,
        )
        return bool(result and int(result) > 32)
    except Exception:
        return False


def _elevation_invocation(lines: List[str]) -> List[str]:
    """A normal PowerShell process which asks Windows to start one hidden elevated PowerShell.

    ``Start-Process -Verb RunAs`` is Windows' supported UAC path. The commands are UTF-16 encoded so
    installation paths with non-ASCII characters never pass through cmd.exe quoting or an OEM code page.
    """
    # Deleting a rule that is already absent is successful cleanup, but netsh returns 1.
    # Run every cleanup line before the final add; the caller then checks the firewall object model
    # instead of treating a localized netsh exit code as the source of truth.
    payload = "$ErrorActionPreference = 'Stop'\r\n" + "\r\n".join(lines) + "\r\nexit $LASTEXITCODE\r\n"
    encoded = base64.b64encode(payload.encode("utf-16le")).decode("ascii")
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    elevated_exe = system_root + r"\System32\WindowsPowerShell\v1.0\powershell.exe"
    literal = elevated_exe.replace("'", "''")
    outer = (
        f"$exe = '{literal}'; "
        f"$elevatedArgs = '-NoProfile -NonInteractive -EncodedCommand {encoded}'; "
        "try { "
        "$p = Start-Process -FilePath $exe -ArgumentList $elevatedArgs -Verb RunAs -WindowStyle Hidden "
        "-PassThru -Wait -ErrorAction Stop; exit $p.ExitCode "
        "} catch { "
        "if ($_.Exception.NativeErrorCode -eq 1223) { exit 1223 }; "
        "[Console]::Error.WriteLine($_.Exception.Message); exit 1 "
        "}"
    )
    return [elevated_exe, "-NoProfile", "-NonInteractive", "-Command", outer]


def last_elevation_detail() -> str:
    return _last_elevation_detail


def run_elevated(lines: List[str]) -> Optional[int]:
    """Show one UAC prompt and wait. Exit code, or None only when the person explicitly said No."""
    global _last_elevation_detail
    if sys.platform != "win32":
        _last_elevation_detail = "not Windows"
        return None
    try:
        result = subprocess.run(
            _elevation_invocation(lines), capture_output=True, text=True, errors="replace",
            timeout=180, creationflags=NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        _last_elevation_detail = "UAC request timed out"
        return 1460
    except Exception as exc:
        _last_elevation_detail = f"could not start UAC: {type(exc).__name__}: {exc}"
        return 1
    if result.returncode == 1223:
        _last_elevation_detail = "UAC declined by user"
        return None
    detail = (result.stderr or result.stdout or "").strip().replace("\r", " ").replace("\n", " ")
    _last_elevation_detail = (f"elevated command exit {result.returncode}" + (f": {detail}" if detail else ""))
    return int(result.returncode)


def firewall_add(exe: str, port: int) -> Optional[bool]:
    """True = rules in place, False = failed, None = declined."""
    code = run_elevated(firewall_add_commands(exe, port))
    if code is None:
        return None
    # A missing legacy rule makes its delete command return 1 even though the final add succeeds.
    # The exact, language-independent object-model query is authoritative.
    ok = firewall_present(exe, port)
    if not ok and code == 0:
        global _last_elevation_detail
        _last_elevation_detail = "elevated command completed but the exact firewall rule was not found"
    return ok


def firewall_remove() -> Optional[bool]:
    if not firewall_present():
        return True
    code = run_elevated(firewall_remove_commands())
    if code is None:
        return None
    ok = not firewall_present()
    if not ok and code == 0:
        global _last_elevation_detail
        _last_elevation_detail = "elevated command completed but firewall rules are still present"
    return ok


# ----------------------------------------------------------------------------- one copy

_mutex = None


EXE_NAME = "scsignature.exe"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _same_path(a: str, b: str) -> bool:
    """Windows path equality (case-insensitive, `\\` and `/` alike) on any OS, so it is testable."""
    import ntpath
    return ntpath.normcase(ntpath.normpath(str(a))) == ntpath.normcase(ntpath.normpath(str(b)))


def stale_copies(own_exe: str, own_pids, processes) -> tuple:
    """(copies started from another folder, True when this very program already runs).

    `processes`: (pid, exe path) of every running SCSignature.exe. The current process (and its parent,
    should a launcher ever re-execute it) is not a copy."""
    others = [(pid, exe) for pid, exe in processes if pid not in own_pids and exe]
    same = any(_same_path(exe, own_exe) for _, exe in others)
    return [pid for pid, exe in others if not _same_path(exe, own_exe)], same


def _running_copies():
    import psutil  # type: ignore
    out = []
    for p in psutil.process_iter(["name"]):
        if (p.info.get("name") or "").lower() == EXE_NAME:      # only this program is examined
            try:
                out.append((p.pid, p.exe() or ""))
            except Exception:
                pass
    return out


def _close_copies(pids) -> None:
    import psutil  # type: ignore
    procs = []
    for pid in pids:
        try:
            proc = psutil.Process(pid)
            proc.terminate()
            procs.append(proc)
        except Exception:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass


def _log(text: str) -> None:
    try:
        from . import journal
        journal.write(text)
    except Exception:
        pass


def single_instance() -> bool:
    """False if this program already runs (Windows only; elsewhere always True).

    Testers ran a 0.4.x installer while an old portable copy from another folder still held the mutex,
    and kept seeing that copy's plaque. Such a copy is closed and this one starts."""
    global _mutex
    if sys.platform != "win32":
        return True
    import ctypes
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = ctypes.c_void_p
    _mutex = k.CreateMutexW(None, False, MUTEX_NAME)
    if k.GetLastError() != 183:          # ERROR_ALREADY_EXISTS
        return True
    if not getattr(sys, "frozen", False):
        return False                     # a source checkout never closes anything
    try:
        stale, same = stale_copies(sys.executable, {os.getpid(), os.getppid()}, _running_copies())
    except Exception:
        return False
    if same or not stale:
        return False
    _log(f"closing {len(stale)} SC Signature copy(ies) started from another folder")
    _close_copies(stale)
    # This handle now keeps the mutex alive: this process is the one copy.
    return True


def stale_run_values(entries, own_exe: str) -> List[str]:
    """Names of HKCU Run values that start SCSignature.exe from another folder."""
    import re
    out = []
    for name, data in entries:
        m = re.search(r'"([^"]*?scsignature\.exe)"|^\s*([^"]*?scsignature\.exe)', str(data or ""), re.IGNORECASE)
        path = (m.group(1) or m.group(2)) if m else None
        if path and not _same_path(path, own_exe):
            out.append(name)
    return out


def remove_stale_autostart() -> List[str]:
    """Delete HKCU Run values pointing at SCSignature.exe in another folder (frozen Windows builds only)."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return []
    try:
        import winreg
        removed = []
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            entries, i = [], 0
            while True:
                try:
                    name, data, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                entries.append((name, data))
                i += 1
            for name in stale_run_values(entries, sys.executable):
                try:
                    winreg.DeleteValue(key, name)
                    removed.append(name)
                except OSError:
                    pass
        if removed:
            _log(f"removed {len(removed)} autostart entry(ies) of SC Signature in another folder")
        return removed
    except Exception:
        return []
