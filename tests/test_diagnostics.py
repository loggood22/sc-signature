"""Diagnostics archive: nothing that identifies the user survives, only the last 100 journal lines."""
import copy
import json
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

from sc_signature import diagnostics as d
from sc_signature.scanner import clear_failure_frames, failure_frame_usage, prune_failure_frames


def _report(monkeypatch, tmp_path, info, lines, private=()):
    home = tmp_path / "Users" / "jdoe"
    monkeypatch.setattr(d.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("USERNAME", "jdoe")
    monkeypatch.setenv("COMPUTERNAME", "DESKTOP-K7Q2ZP")
    monkeypatch.setenv("USERPROFILE", r"C:\Users\synthetic")
    return home, d.build_report(info, lines, private=private)


def test_failure_frame_storage_is_bounded_and_clear_does_not_delete_text_logs(tmp_path):
    logs = tmp_path / "logs"
    for folder in ("unread", "unknown"):
        path = logs / folder
        path.mkdir(parents=True)
        for index in range(5):
            (path / f"{index:02d}.png").write_bytes(b"x" * (index + 1))
    journal = logs / "mode.log"
    journal.write_text("keep me", encoding="utf-8")

    assert failure_frame_usage(logs) == (10, 30)
    prune_failure_frames(2, logs)
    assert failure_frame_usage(logs) == (4, 18)
    assert clear_failure_frames(logs) == 4
    assert failure_frame_usage(logs) == (0, 0)
    assert journal.read_text(encoding="utf-8") == "keep me"


def test_turning_logging_off_removes_only_accumulated_diagnostics(tmp_path):
    logs = tmp_path / "logs"
    (logs / "unread").mkdir(parents=True)
    (logs / "unknown").mkdir(parents=True)
    for path in (logs / "mode.log", logs / "mode.old.log", logs / "link.log", logs / "link.old.log",
                 logs / "unread" / "one.png", logs / "unknown" / "two.png"):
        path.write_bytes(b"diagnostic")
    keep = logs / "keep.txt"
    keep.write_text("keep", encoding="utf-8")
    assert d.clear_collected_data([tmp_path]) == 6
    assert keep.read_text(encoding="utf-8") == "keep"


def test_mode_journal_writes_only_after_opt_in(monkeypatch, tmp_path):
    from sc_signature import journal
    path = tmp_path / "logs" / "mode.log"
    monkeypatch.setattr(journal, "_path", path)
    monkeypatch.setattr(journal, "enabled", False)
    journal.write("off")
    assert not path.exists()
    journal.enabled = True
    journal.write("on")
    assert "on" in path.read_text(encoding="utf-8")


def test_home_path_user_pin_and_ip_are_scrubbed(monkeypatch, tmp_path):
    home = tmp_path / "Users" / "jdoe"
    info = {
        "version": "0.1.7",
        "area": f"Area 2560x1440 · game window · loaded from {home / 'config.json'}",
        "bindings": r"C:\Program Files\Roberts Space Industries\StarCitizen\LIVE\actionmaps.xml",
        "server": "JDoe-PC at 192.168.1.23:8765, also fe80::1c2b:3d4e:5f60:7a8b%12 and ::1",
        "pin note": "PIN 4821, url http://192.168.1.23:8765/?pin=4821",
        "who": "logged in as JDOE on desktop-k7q2zp",
        "ship": "Vulture",
    }
    lines = ["12:34:56.789 tab SCAN context=ship", "12:35:00.001 pin 4821 typed by synthetic-user"]
    _, text = _report(monkeypatch, tmp_path, info, lines, private=["4821", "JDoe-PC"])
    low = text.lower()
    assert "jdoe" not in low
    assert "desktop-k7q2zp" not in low
    assert "4821" not in text
    assert "192.168" not in text and "fe80" not in low and "::1" not in text
    assert str(home).lower() not in low and "program files" not in low and "c:\\" not in low
    assert "<path>" in text and "<ip>" in text and "<pin>" in text and "<user>" in text
    # what the report is for survives
    assert "0.1.7" in text and "2560x1440" in text and "12:34:56.789" in text and "Vulture" in text


def test_posix_and_tilde_paths(monkeypatch, tmp_path):
    _, text = _report(monkeypatch, tmp_path, {"a": "/opt/scsig/logs/mode.log and ~/x/y.txt", "b": "SHIP/SCAN"}, [])
    assert "/opt/" not in text and "~/x" not in text
    assert "SHIP/SCAN" in text


def test_only_last_100_log_lines(monkeypatch, tmp_path):
    lines = [f"line {i:04d}" for i in range(250)]
    _, text = _report(monkeypatch, tmp_path, {"version": "x"}, lines)
    assert "line 0149" not in text
    assert "line 0150" in text and "line 0249" in text
    assert sum(1 for ln in text.splitlines() if ln.startswith("line ")) == 100


def test_link_log_is_included_and_scrubbed():
    text = d.build_report(
        {"version": "x"}, [], private=("secret-device",),
        link_log_lines=["direct discovery started on 2 physical LAN interface(s)",
                        "reverse connecting to 192.168.1.23:49152 secret-device"],
    )
    assert "logs/link.log" in text
    assert "direct discovery started on 2" in text
    assert "192.168.1.23" not in text and "secret-device" not in text
    assert "reverse connecting to <ip>:49152 <user>" in text


def test_tail_and_zip(tmp_path):
    log = tmp_path / "mode.log"
    log.write_text("".join(f"l{i}\n" for i in range(300)), encoding="utf-8")
    assert d.tail(log) == [f"l{i}" for i in range(200, 300)]
    assert d.tail(tmp_path / "missing.log") == []
    unread = tmp_path / "logs" / "unread" / "one.png"
    unknown = tmp_path / "logs" / "unknown" / "two.png"
    ignored = tmp_path / "logs" / "other" / "secret.png"
    for frame, data in ((unread, b"one"), (unknown, b"two"), (ignored, b"no")):
        frame.parent.mkdir(parents=True, exist_ok=True)
        frame.write_bytes(data)
    out = d.write_zip(tmp_path / "sub" / "diag.zip", "hello\n", [unread, unknown, ignored])
    with zipfile.ZipFile(out) as z:
        assert z.namelist() == ["diagnostics.txt", "ocr-failures/unread/one.png",
                                "ocr-failures/unknown/two.png"]
        assert z.read("diagnostics.txt").decode("utf-8") == "hello\n"
        assert z.read("ocr-failures/unread/one.png") == b"one"


def test_bool_values_and_os_text():
    assert "yes" in d.build_report({"model": True}, [])
    assert d.os_text()
    assert isinstance(d.line_model_present(), bool)


def test_firewall_rule_profiles_from_read_only_netsh(monkeypatch):
    output = """Rule Name: SC Signature - devices\nEnabled: Yes\nProfiles: Domain,Private,Public\n"""
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args, 0, output, "")

    monkeypatch.setattr(d.sys, "platform", "win32")
    monkeypatch.setattr(d.subprocess, "run", run)
    status = d.firewall_rule_status()
    assert status == {"present": True, "profiles": ["Domain", "Private", "Public"]}
    assert calls[0][0][:5] == ["netsh", "advfirewall", "firewall", "show", "rule"]
    assert calls[0][0][-1] == "verbose"
    assert d.firewall_rule_text(status) == "present; profiles=Domain, Private, Public"


def test_missing_or_unreadable_firewall_rule(monkeypatch):
    monkeypatch.setattr(d.sys, "platform", "win32")
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", ""))
    assert d.firewall_rule_status()["present"] is False
    monkeypatch.setattr(d.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no netsh")))
    assert d.firewall_rule_status()["present"] is None


def test_windows_network_profiles_are_unique(monkeypatch):
    import sc_signature.netguard as netguard
    monkeypatch.setattr(d.sys, "platform", "win32")
    monkeypatch.setattr(netguard, "network_category", lambda host: {"10.0.0.1": "Private", "10.0.0.2": "Private",
                                                                    "10.0.0.3": "DomainAuthenticated"}.get(host))
    assert d.windows_network_profiles(["10.0.0.1", "10.0.0.2", "10.0.0.3"]) == "Private, Domain"


def test_app_report_contains_link_evidence(monkeypatch):
    from sc_signature import app as app_module
    from sc_signature.config import DEFAULTS
    server = SimpleNamespace(
        client_count=0, address_text="192.168.1.20:8765", addresses=["192.168.1.20"],
        bonjour_status="registered",
        connection_stats=lambda: {"tcp_total": 3, "tcp_last_60s": 2, "successful": 1,
                                  "refused": {"bad_code": 1}, "running_s": 80.0},
    )
    app = app_module.App.__new__(app_module.App)
    app.ocr_backend, app.ocr_engine, app.demo = "windows", "Windows OCR", False
    app.cfg = copy.deepcopy(DEFAULTS)
    app.cfg.update(language="en", mode="auto")
    app.cfg["overlay"].update(show=True, alpha=0.9, hotkey="Ctrl+Shift+O",
                              anchor="top-right", x_pct=95, y_pct=5)
    app._overlay_policy, app._overlay_warning = None, ""
    app._threat_debug = {
        "state": "hidden", "enabled": True, "telemetry": True,
        "alert": "prox", "game process focused": False,
    }
    app.cfg["threat_frame"]["enabled"] = True
    reverse = SimpleNamespace(client_count=0, discovery_socket_count=2, pending_connection_count=0, error=None)
    app.hub = SimpleNamespace(telemetry_on=True, telemetry=SimpleNamespace(status="live"), server=server,
                              reverse=reverse, client_count=server.client_count)
    monkeypatch.setattr(app_module.capture, "game_rect", lambda: {"width": 2560, "height": 1600})
    monkeypatch.setattr(app_module.capture, "area_status", lambda: "Area 2560x1600 · game window · not tested")
    monkeypatch.setattr(d, "firewall_rule_status", lambda: {"present": True, "profiles": ["Private"]})
    monkeypatch.setattr(d, "windows_network_profiles", lambda addresses: "Private")
    info = app._diagnostics_info()
    assert info["windows network profiles"] == "Private"
    assert info["firewall rule"] == "present; profiles=Private"
    assert info["bonjour/mdns"] == "registered"
    assert info["incoming tcp total / last 60s"] == "3 / 2"
    assert info["incoming successful"] == 1
    assert info["incoming refused by code"] == "bad_code=1"
    assert info["direct discovery sockets"] == 2
    assert "connection help" not in info
    assert "not tested" in info["area"]
    assert info["threat frame configured"] == "on"
    assert info["threat frame state"] == "hidden"
    assert info["threat frame alert"] == "prox"
    assert info["threat frame game process focused"] is False

    app.cfg = {"language": "en"}  # a partial/old config must use current defaults in the report
    defaults_info = app._diagnostics_info()
    assert defaults_info["mode"] == DEFAULTS["mode"]
    assert defaults_info["overlay"] == "off"
    assert defaults_info["overlay alpha"] == "88%"
    assert "overlay content" not in defaults_info
    assert defaults_info["overlay hotkey"] == DEFAULTS["overlay"]["hotkey"]
