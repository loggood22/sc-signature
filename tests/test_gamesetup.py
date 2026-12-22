"""Installer setup step: finding the game (fake folders only) and the one-line USER.cfg change, undone exactly."""
import base64
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from sc_signature import gamesetup as G
from sc_signature import netguard
from sc_signature.config import Config


def fake_game(root: Path, *channels: str) -> Path:
    """A stand-in with a real-sized program file (the rule: has_game_files)."""
    sc = root / "StarCitizen"
    for ch in channels:
        exe = sc / ch / "Bin64" / "StarCitizen.exe"
        exe.parent.mkdir(parents=True)
        with open(exe, "wb") as f:
            f.write(b"MZ")
            f.truncate(G.MIN_GAME_FILE_BYTES)
    return sc


def test_empty_placeholder_folders_are_not_offered_as_the_game(tmp_path, monkeypatch):
    """Owner 25.11: D:\\SCFake\\StarCitizen\\LIVE|PTU with an empty Bin64\\StarCitizen.exe was shown as the game."""
    fake = tmp_path / "SCFake" / "StarCitizen"
    for ch in ("LIVE", "PTU"):
        (fake / ch / "Bin64").mkdir(parents=True)
        (fake / ch / "Bin64" / "StarCitizen.exe").write_bytes(b"")          # exactly what is on his PC
        (fake / ch / "USER.cfg").write_text("r_DisplayInfo = 0\n", encoding="utf-8")
    (fake / "EPTU" / "Bin64").mkdir(parents=True)                          # an empty Bin64 alone
    (fake / "HOTFIX" / "Bin64").mkdir(parents=True)
    (fake / "HOTFIX" / "Bin64" / "StarCitizen.exe").write_bytes(b"not a program" * 100_000)   # big, but no "MZ"
    real = fake_game(tmp_path / "Games", "LIVE")
    p4k = tmp_path / "Other" / "StarCitizen" / "PTU"
    p4k.mkdir(parents=True)
    with open(p4k / "Data.p4k", "wb") as f:
        f.truncate(G.MIN_GAME_FILE_BYTES)
    monkeypatch.setenv("SCSIG_GAME_SEARCH", ";".join(str(p) for p in (tmp_path / "SCFake", tmp_path / "Games",
                                                                       tmp_path / "Other")))
    found = sorted(str(i.channel_dir) for i in G.find_installs())
    assert found == sorted([str(real / "LIVE"), str(p4k)])
    assert G.channels_in(fake) == [] and G.channel_of(fake / "LIVE") is None
    state = G.SetupState(tmp_path / "data" / "setup_state.json")
    assert G.enable(fake / "LIVE", state).startswith("skipped")               # and nothing is written there
    assert (fake / "LIVE" / "USER.cfg").read_text(encoding="utf-8") == "r_DisplayInfo = 0\n"


@pytest.fixture
def state(tmp_path):
    return G.SetupState(tmp_path / "data" / "setup_state.json")


def test_telemetry_reader_is_on_by_default_but_an_explicit_off_choice_survives(tmp_path):
    fresh = Config(tmp_path / "fresh.json")
    assert fresh["telemetry"]["enabled"] is True

    saved = tmp_path / "saved.json"
    saved.write_text(json.dumps({"config_version": 5, "telemetry": {"enabled": False}}), encoding="utf-8")
    assert Config(saved)["telemetry"]["enabled"] is False


def test_enabling_game_telemetry_also_enables_and_saves_the_reader(tmp_path):
    cfg = Config(tmp_path / "config.json")
    cfg["telemetry"]["enabled"] = False
    cfg.save()
    G.enable_client_telemetry(cfg)
    assert Config(cfg.path)["telemetry"]["enabled"] is True


def test_find_only_where_asked(tmp_path, monkeypatch):
    monkeypatch.delenv("SCSIG_GAME_SEARCH", raising=False)
    fake_game(tmp_path / "Games" / "Roberts Space Industries", "LIVE", "PTU")
    (tmp_path / "Other" / "StarCitizen" / "LIVE").mkdir(parents=True)        # no exe: not a game
    found = G.find_installs(roots=[tmp_path])
    assert [(i.channel, i.channel_dir.relative_to(tmp_path).as_posix()) for i in found] == [
        ("LIVE", "Games/Roberts Space Industries/StarCitizen/LIVE"),
        ("PTU", "Games/Roberts Space Industries/StarCitizen/PTU")]
    monkeypatch.setenv("SCSIG_GAME_SEARCH", str(tmp_path / "Games"))
    assert len(G.find_installs()) == 2             # the test switch: only that folder, no launcher, no drives


def test_launcher_log_paths_only(tmp_path):
    """Lines as in the owner's log.log (JSON-escaped backslashes); only folder paths come out."""
    log = tmp_path / "log.log"
    log.write_text(
        '{"t":"2026-11-22","info":"[Launcher::launch] Launching Star Citizen LIVE from (D:\\\\SCFake\\\\StarCitizen\\\\LIVE)"}\n'
        '{"info":"[LauncherSupport::validateNonExistantDirectories] R:\\\\SC,R:\\\\SC\\\\StarCitizen"}\n'
        '{"info":"Installing Star Citizen LIVE live at C:\\\\Program Files\\\\Roberts Space Industries\\\\StarCitizen (type: update"}\n'
        '{"info":"user someone@example.com signed in"}\n', encoding="utf-8")
    roots = sorted(str(r).replace("/", "\\") for r in G.roots_from_logs([log]))
    assert roots == ["C:\\Program Files\\Roberts Space Industries\\StarCitizen", "D:\\SCFake\\StarCitizen",
                     "R:\\SC\\StarCitizen"]


def test_enable_appends_one_line_and_disable_restores_bytes(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    original = b"r_DisplayInfo = 0\r\n; my comment\r\nsys_MaxFPS = 144"          # no newline at the end
    cfg.write_bytes(original)
    msg = G.enable(live, state)
    assert "added" in msg and G.grpc_state(cfg) == "on"
    assert cfg.read_bytes() == original + b"\r\ngrpc.client.server.enabled = 1\r\n"
    backups = list(live.glob("USER.cfg.scsig-backup-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == original
    assert "already" in G.enable(live, state) and cfg.read_bytes().count(b"grpc") == 1   # twice = once
    assert "removed" in G.disable(cfg, state)
    assert cfg.read_bytes() == original                                            # byte for byte
    assert not list(live.glob("USER.cfg.scsig-backup-*"))                         # its backup is gone too
    assert str(cfg) not in G.SetupState(state.path).files


def test_disable_after_the_person_edited_the_file(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    cfg.write_bytes(b"a = 1\n")
    G.enable(live, state)
    cfg.write_bytes(cfg.read_bytes() + b"b = 2\n")                                 # a user line after the app line
    G.disable(cfg, state)
    assert cfg.read_bytes() == b"a = 1\nb = 2\n"
    assert len(list(live.glob("USER.cfg.scsig-backup-*"))) == 1                   # differs from now: kept


def test_created_file_is_removed_again(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    assert "created" in G.enable(live, state)
    assert cfg.read_bytes() == b"grpc.client.server.enabled = 1\r\n"
    G.disable(cfg, state)
    assert not cfg.exists()


def test_their_zero_is_respected(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    cfg.write_bytes(b"grpc.client.server.enabled = 0\n")
    assert "left as you wrote it" in G.enable(live, state)
    assert cfg.read_bytes() == b"grpc.client.server.enabled = 0\n" and not state.files
    assert "did not add" in G.disable(cfg, state)


def test_explicit_consent_can_override_zero_and_uninstall_restores_it(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    original = b"grpc.client.server.enabled = 0\r\nmy_setting = 7\r\n"
    cfg.write_bytes(original)
    assert "added" in G.enable(live, state, override_off=True)
    assert G.grpc_state(cfg) == "on"
    assert cfg.read_bytes() == original + b"grpc.client.server.enabled = 1\r\n"
    assert "removed" in G.disable(cfg, state)
    assert cfg.read_bytes() == original


def test_reenable_after_user_zero_does_not_orphan_saved_old_line(tmp_path, state):
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    cfg = live / "USER.cfg"
    original = b"my_setting = 7\r\n"
    cfg.write_bytes(original)
    assert "added" in G.enable(live, state)
    with cfg.open("ab") as f:
        f.write(b"grpc.client.server.enabled = 0\r\n")

    assert "added" in G.enable(live, state, override_off=True)
    assert cfg.read_bytes().count(G.LINE.encode("ascii")) == 1
    assert "removed" in G.disable(cfg, state)
    assert cfg.read_bytes() == original + b"grpc.client.server.enabled = 0\r\n"


def test_not_a_game_folder(tmp_path, state):
    (tmp_path / "LIVE").mkdir()
    assert "skipped" in G.enable(tmp_path / "LIVE", state)
    assert not (tmp_path / "LIVE" / "USER.cfg").exists()


def test_cli_report(tmp_path, monkeypatch):
    monkeypatch.setenv("SCSIG_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SCSIG_GAME_SEARCH", str(tmp_path))
    # This test exercises only fake USER.cfg files. Never let --uninstall-cleanup inspect or mutate
    # the host Windows firewall when the suite happens to run on a real tester PC.
    monkeypatch.setattr(netguard, "firewall_present", lambda: False)
    live = fake_game(tmp_path, "LIVE") / "LIVE"
    report = tmp_path / "r.json"
    G.main(["--setup", "--silent", "--channel", str(live), "--report", str(report)])
    assert "created" in report.read_text() and G.grpc_state(live / "USER.cfg") == "on"
    G.main(["--find-games", "--report", str(report)])
    assert '"telemetry": "on"' in report.read_text()
    G.main(["--uninstall-cleanup", "--report", str(report)])
    assert not (live / "USER.cfg").exists()


def test_firewall_rule_is_program_port_only_on_every_profile():
    lines = netguard.firewall_add_commands(r"C:\Users\x\AppData\Local\Programs\SC Signature\SCSignature.exe", 8765)
    adds = [l for l in lines if " add rule " in l]
    assert len(adds) == 1
    rule = adds[0]
    assert 'program="C:\\Users\\x\\AppData\\Local\\Programs\\SC Signature\\SCSignature.exe"' in rule
    assert "action=allow" in rule and "profile=any" in rule
    assert "protocol=TCP" in rule and "localport=8765" in rule and "remoteip=localsubnet" in rule
    assert "5353" not in rule and "action=block" not in rule
    assert lines[:-1] == netguard.firewall_remove_commands()      # new and legacy names are removed first
    assert len(netguard.LEGACY_RULES) == 3                         # update/uninstall cleans legacy rules


def test_firewall_presence_does_not_trust_localized_netsh_exit_code(monkeypatch):
    monkeypatch.setattr(netguard.sys, "platform", "win32")
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        present = "SC Signature - devices'" in command[-1]
        return SimpleNamespace(returncode=0, stdout="SCSIG_RULE_PRESENT" if present else "")
    monkeypatch.setattr(netguard.subprocess, "run", run)
    assert netguard.firewall_present()
    assert calls and all(call[0] == "powershell" for call in calls)


def test_exact_firewall_verification_checks_the_entire_narrow_rule(monkeypatch):
    monkeypatch.setattr(netguard.sys, "platform", "win32")
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="SCSIG_RULE_PRESENT")
    monkeypatch.setattr(netguard.subprocess, "run", run)
    exe = r"C:\Users\x\AppData\Local\Programs\SC Signature\SCSignature.exe"
    assert netguard.firewall_present(exe, 8765)
    script = calls[0][-1]
    for expected in (
        "Get-NetFirewallRule", "Get-NetFirewallPortFilter", "Get-NetFirewallApplicationFilter",
        "Get-NetFirewallAddressFilter", "Inbound", "Allow", "Any", "TCP", "8765",
        "LocalSubnet", exe,
    ):
        assert expected in script
    assert "$r.Count -eq 1" in script and "$ok -eq 1" in script


def test_missing_firewall_rule_is_false_even_when_command_succeeds(monkeypatch):
    monkeypatch.setattr(netguard.sys, "platform", "win32")
    monkeypatch.setattr(netguard.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout=""))
    assert not netguard.firewall_present()


def test_elevation_uses_supported_powershell_run_as_without_cmd_quoting(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    line = r'netsh advfirewall firewall add rule name="SC Signature - devices" dir=in action=allow'
    invocation = netguard._elevation_invocation([line])
    assert invocation[0].endswith(r"System32\WindowsPowerShell\v1.0\powershell.exe")
    outer = invocation[-1]
    assert "Start-Process" in outer and "-Verb RunAs" in outer and "-Wait" in outer
    encoded = re.search(r"-EncodedCommand ([A-Za-z0-9+/=]+)", outer).group(1)
    payload = base64.b64decode(encoded).decode("utf-16le")
    assert line in payload
    assert "if ($LASTEXITCODE -ne 0)" not in payload
    assert payload.endswith("exit $LASTEXITCODE\r\n")
    assert "cmd.exe" not in outer


def test_elevation_does_not_abort_when_an_obsolete_rule_is_already_absent(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    lines = netguard.firewall_add_commands(r"C:\Apps\SCSignature.exe", 8765)
    encoded = re.search(
        r"-EncodedCommand ([A-Za-z0-9+/=]+)", netguard._elevation_invocation(lines)[-1]
    ).group(1)
    payload = base64.b64decode(encoded).decode("utf-16le")
    assert all(line in payload for line in lines)
    assert payload.index(lines[0]) < payload.index(lines[-1])
    assert "exit $LASTEXITCODE" not in payload[:payload.index(lines[-1])]


def test_firewall_state_check_wins_over_cleanup_exit_code(monkeypatch):
    monkeypatch.setattr(netguard, "run_elevated", lambda _lines: 1)
    monkeypatch.setattr(netguard, "firewall_present", lambda *_args: True)
    assert netguard.firewall_add(r"C:\Apps\SCSignature.exe", 8765) is True

    states = iter((True, False))
    monkeypatch.setattr(netguard, "firewall_present", lambda: next(states))
    assert netguard.firewall_remove() is True


def test_elevation_reports_explicit_uac_decline(monkeypatch):
    monkeypatch.setattr(netguard.sys, "platform", "win32")
    monkeypatch.setattr(netguard, "_elevation_invocation", lambda _lines: ["powershell"])
    monkeypatch.setattr(netguard.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1223, stdout="", stderr=""
    ))
    assert netguard.run_elevated(["anything"]) is None
    assert netguard.last_elevation_detail() == "UAC declined by user"


def test_elevation_failure_keeps_actionable_detail(monkeypatch):
    monkeypatch.setattr(netguard.sys, "platform", "win32")
    monkeypatch.setattr(netguard, "_elevation_invocation", lambda _lines: ["powershell"])
    monkeypatch.setattr(netguard.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=1, stdout="", stderr="blocked by policy"
    ))
    assert netguard.run_elevated(["anything"]) == 1
    assert "blocked by policy" in netguard.last_elevation_detail()


def test_installer_offers_the_inbound_firewall_rule_ticked_by_default():
    installer = (Path(__file__).parents[1] / "packaging" / "windows" / "SCSignature.iss").read_text(
        encoding="utf-8-sig"
    )
    run_line = next(line for line in installer.splitlines() if 'StatusMsg: "{cm:RunSetup}"' in line)
    assert "waituntilterminated" in run_line
    assert "skipifsilent" in run_line
    assert "postinstall" not in run_line
    assert "--installer" not in run_line
    # The tablet connects to the PC: the inbound rule is a task, ticked by default, run once with UAC.
    task = next(line for line in installer.splitlines() if line.startswith('Name: "firewall"'))
    assert "unchecked" not in task and "{cm:TaskFirewall}" in task
    fw_run = next(line for line in installer.splitlines() if 'Parameters: "--firewall add"' in line)
    assert "Tasks: firewall" in fw_run and "waituntilterminated" in fw_run and "skipifsilent" in fw_run
    assert "ru.TaskFirewall=" in installer and "en.TaskFirewall=" in installer
    assert "MinVersion=10.0.19041" in installer
    assert "en.WinVersionTooLowError=" in installer and "ru.WinVersionTooLowError=" in installer
    start_line = next(line for line in installer.splitlines() if 'Description: "{cm:RunNow}"' in line)
    assert "postinstall" in start_line and "unchecked" not in start_line
    setup_ui = (Path(__file__).parents[1] / "sc_signature" / "setupui.py").read_text(encoding="utf-8")
    assert "_firewall(" not in setup_ui
    assert "run_elevated" not in setup_ui and "open_firewall" not in setup_ui
    assert "apply_telemetry()" in setup_ui


def test_a_copy_from_another_folder_is_closed_but_the_same_program_stays_one_copy():
    own = r"C:\Users\x\AppData\Local\Programs\SC Signature\SCSignature.exe"
    old = r"D:\Downloads\SCSignature-0.3.2\SCSignature.exe"
    stale, same = netguard.stale_copies(own, {10, 9}, [(10, own), (21, old), (22, old.upper())])
    assert stale == [21, 22] and not same                # an old portable copy: close it, start this one
    stale, same = netguard.stale_copies(own, {10}, [(10, own), (30, own.lower().replace("\\", "/"))])
    assert same and stale == []                          # this program again: stay the running copy
    assert netguard.stale_copies(own, {10}, [(10, own)]) == ([], False)


def test_autostart_entries_of_other_folders_are_removed_current_stays():
    own = r"C:\Users\x\AppData\Local\Programs\SC Signature\SCSignature.exe"
    entries = [
        ("SC Signature", f'"{own}"'),                                        # what the installer writes
        ("SCSig old", r'"D:\Downloads\SCSignature-0.3.2\SCSignature.exe" --tray'),
        ("SCSig unquoted", r"R:\Portable SC\SCSignature.exe"),
        ("OneDrive", r'"C:\Program Files\Microsoft OneDrive\OneDrive.exe" /background'),
    ]
    assert netguard.stale_run_values(entries, own) == ["SCSig old", "SCSig unquoted"]


# ----------------------------------------------------------------------------- 5.0 LIVE passphrase (19.12.2026)

def fake_game_5(root: Path, channel: str = "LIVE", version: str = "5.0.205.33738") -> Path:
    ch = fake_game(root, channel) / channel
    (ch / "build_manifest.id").write_text(json.dumps({"Data": {"Version": version}}), encoding="utf-8")
    return ch


def test_passphrase_reading_last_assignment_wins_quotes_and_comments():
    data = (b"; server.game.telemetry.passphrase = commented\r\n"
            b"server.game.telemetry.passphrase = first\r\n"
            b"Server.Game.Telemetry.Passphrase = \"a;b--c\"\r\n")
    assert G.passphrase_in(data) == "a;b--c"
    assert G.passphrase_in(b"server.game.telemetry.passphrase =   \r\n") is None
    assert G.passphrase_in(b"grpc.client.server.enabled = 1\r\n") is None


def test_5_0_enable_adds_a_generated_passphrase_never_recorded_and_disable_restores_bytes(tmp_path, state):
    live = fake_game_5(tmp_path)
    cfg = live / "USER.cfg"
    original = b"sys_MaxFPS = 144\r\n"
    cfg.write_bytes(original)
    assert "added" in G.enable(live, state)
    data = cfg.read_bytes()
    for line in G.TELEMETRY_5_LINES:
        assert line.encode("ascii") in data
    secret = G.read_passphrase(cfg)
    assert secret and re.fullmatch(r"[0-9a-f]{64}", secret)
    assert G.passphrase_state(cfg) == "set"
    saved = G.SetupState(state.path).path.read_text(encoding="utf-8")
    assert secret not in saved and G.PASS_MASK in saved          # the state file never holds the secret
    assert "already" in G.enable(live, state)                     # second run: nothing new
    assert cfg.read_bytes() == data
    assert "removed" in G.disable(cfg, state)
    assert cfg.read_bytes() == original


def test_5_0_their_own_passphrase_is_kept_and_not_duplicated(tmp_path, state):
    live = fake_game_5(tmp_path)
    cfg = live / "USER.cfg"
    cfg.write_bytes(b"server.game.telemetry.passphrase = mine-is-this\r\n")
    G.enable(live, state)
    assert G.read_passphrase(cfg) == "mine-is-this"
    assert cfg.read_bytes().lower().count(G.PASS_KEY.encode("ascii")) == 1


def test_5_0_created_file_with_passphrase_is_removed_again(tmp_path, state):
    live = fake_game_5(tmp_path)
    cfg = live / "USER.cfg"
    assert "created" in G.enable(live, state)
    assert G.read_passphrase(cfg)
    G.disable(cfg, state)
    assert not cfg.exists()


def test_5_0_generated_passphrase_goes_even_after_the_person_edited_the_file(tmp_path, state):
    live = fake_game_5(tmp_path)
    cfg = live / "USER.cfg"
    cfg.write_bytes(b"a = 1\n")
    G.enable(live, state)
    cfg.write_bytes(cfg.read_bytes() + b"b = 2\n")                 # a foreign line after the added ones
    G.disable(cfg, state)
    left = cfg.read_bytes()
    assert G.PASS_KEY.encode("ascii") not in left and b"b = 2" in left and left.startswith(b"a = 1\n")


def test_5_0_profile_passphrase_is_read_and_not_duplicated_in_user_cfg(tmp_path, state):
    """LIVE 5.0.205 (19.12.2026): with telemetry switched on in the game, the passphrase lives in the profile
    (attributes.xml GameTelemetryPassphrase) and USER.cfg may have none. Read it; never add a second one."""
    live = fake_game_5(tmp_path)
    attrs = live / G.PROFILE_ATTRIBUTES
    attrs.parent.mkdir(parents=True)
    attrs.write_text('<Attributes>\n <Attr name="GameTelemetryEnabled" value="1"/>\n'
                     ' <Attr name="GameTelemetryPassphrase" value="from-the-game&amp;x"/>\n</Attributes>\n', encoding="utf-8")
    cfg = live / "USER.cfg"
    cfg.write_bytes(b"g_language = english\r\n")
    assert G.read_passphrase(cfg) == "from-the-game&x"
    assert G.passphrase_state(cfg) == "profile"
    G.enable(live, state)
    assert G.PASS_KEY.encode("ascii") not in cfg.read_bytes()
    cfg.write_bytes(cfg.read_bytes() + b"server.game.telemetry.passphrase = mine\r\n")
    assert G.read_passphrase(cfg) == "mine"                          # an explicit USER.cfg value wins
