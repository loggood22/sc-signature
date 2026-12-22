"""Command log (0.9.2): opt-in, one JSON line per tap, never the passphrase."""
import json

from sc_signature import cmdlog


def test_command_log_is_off_until_opted_in(tmp_path, monkeypatch):
    monkeypatch.setattr(cmdlog, "_path", tmp_path / "logs" / "commands.log")
    monkeypatch.setattr(cmdlog, "enabled", False)
    cmdlog.write("command", action="mobiglas", ok=False, reason="x")
    assert not (tmp_path / "logs" / "commands.log").exists()


def test_command_log_writes_json_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(cmdlog, "_path", tmp_path / "logs" / "commands.log")
    monkeypatch.setattr(cmdlog, "enabled", True)
    cmdlog.write("trigger", action="mobiglas", status="OK", game_message="")
    cmdlog.write("command", action="mobiglas", ok=True, reason="OK")
    lines = (tmp_path / "logs" / "commands.log").read_text(encoding="utf-8").splitlines()
    assert [json.loads(l)["kind"] for l in lines] == ["trigger", "command"]
    assert json.loads(lines[1])["action"] == "mobiglas"


def test_trigger_log_never_carries_the_passphrase(tmp_path, monkeypatch):
    from unittest.mock import Mock, patch
    from sc_signature.hub import Hub
    from sc_signature.telemetry import GrpcSource
    monkeypatch.setattr(cmdlog, "_path", tmp_path / "commands.log")
    monkeypatch.setattr(cmdlog, "enabled", True)
    marker = "synthetic-pass-marker-9f"
    hub = Hub.__new__(Hub)
    hub.controller = Mock(game_actions={"mobiglas": False})
    source = Mock(spec=GrpcSource)
    source.address = "127.0.0.1:1"
    source._secret = lambda: marker
    hub._tsource = source
    with patch("grpc.insecure_channel", side_effect=RuntimeError(marker)):
        ok, status = Hub._trigger_game_action(hub, "mobiglas", 0)
    assert not ok and status == "FAILED"
    text = (tmp_path / "commands.log").read_text(encoding="utf-8")
    assert "EXCEPTION" in text and marker not in text
