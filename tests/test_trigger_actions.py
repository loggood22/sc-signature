"""19.12.2026: Trigger Actions off in the game = every TriggerGameAction FAILED with an empty message."""
from sc_signature.gamesetup import PROFILE_ATTRIBUTES, trigger_actions_enabled


def _profile(tmp_path, attrs):
    f = tmp_path / PROFILE_ATTRIBUTES
    f.parent.mkdir(parents=True)
    f.write_text("<Attributes>" + attrs + "</Attributes>", encoding="utf-8")


def test_absent_attribute_is_off(tmp_path):
    _profile(tmp_path, '<Attr name="GameTelemetryEnabled" value="1"/>')
    assert trigger_actions_enabled(tmp_path) is False


def test_profile_on(tmp_path):
    _profile(tmp_path, '<Attr name="GameTelemetryEnabled" value="1"/><Attr name="GameTelemetryTriggerActions" value="1"/>')
    assert trigger_actions_enabled(tmp_path) is True


def test_profile_explicit_off(tmp_path):
    _profile(tmp_path, '<Attr name="GameTelemetryTriggerActions" value="0"/>')
    assert trigger_actions_enabled(tmp_path) is False


def test_user_cfg_wins(tmp_path):
    _profile(tmp_path, '<Attr name="GameTelemetryTriggerActions" value="0"/>')
    (tmp_path / "USER.cfg").write_text("g_language = english\nserver.game.telemetry.trigger.actions.enabled = 1\n")
    assert trigger_actions_enabled(tmp_path) is True


def test_unreadable_profile_is_unknown(tmp_path):
    assert trigger_actions_enabled(tmp_path) is None
