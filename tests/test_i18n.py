"""Interface texts: every key in both languages, every t("...") used in the code exists, placeholders agree."""
import json
import re
import string
from pathlib import Path

from sc_signature import i18n

PKG = Path(__file__).resolve().parent.parent / "sc_signature"
TABLE = json.loads((PKG / "i18n.json").read_text(encoding="utf-8"))
USE = re.compile(r"""\bt\(\s*(["'])([^"']+)\1""")


def _fields(text):
    return sorted(f for _, f, _, _ in string.Formatter().parse(text) if f is not None)


def test_both_languages_have_every_key_non_empty():
    assert set(TABLE) == {"en", "ru"}
    assert set(TABLE["en"]) == set(TABLE["ru"])
    for lang in ("en", "ru"):
        for k, v in TABLE[lang].items():
            assert isinstance(v, str) and v.strip(), (lang, k)


def test_every_used_key_exists():
    used = set()
    for p in PKG.glob("*.py"):
        used |= {m.group(2) for m in USE.finditer(p.read_text(encoding="utf-8"))}
    assert used, "no t(...) calls found"
    missing = sorted(k for k in used if k not in TABLE["en"])
    assert not missing, missing


def test_placeholders_match():
    for k, en in TABLE["en"].items():
        assert _fields(en) == _fields(TABLE["ru"][k]), k


def test_russian_is_actually_russian():
    cyr = re.compile("[а-яё]", re.I)
    same_ok = {"lang.en", "lang.ru", "pair.pin", "status.lan_on",   # names / numbers only
               "bp.method.ROC"}                                   # the vehicle's name
    for k, ru in TABLE["ru"].items():
        if k not in same_ok:
            assert cyr.search(ru), k


def test_t_and_switching():
    try:
        assert i18n.set_language("en") == "en"
        assert i18n.t("tray.quit") == "Quit"
        assert i18n.t("tray.settings") == "Settings…"
        assert i18n.t("status.lan_error", error="port busy") == "LAN server: port busy"
        assert i18n.set_language("ru") == "ru"
        assert i18n.t("tray.quit") == "Выход"
        assert i18n.t("tray.settings") == "Настройки…"
        assert i18n.t("status.lan_error", error="port busy") == "LAN-сервер: port busy"
        assert i18n.t("no.such.key") == "no.such.key"
    finally:
        i18n.set_language("en")


def test_english_is_the_fallback_independent_of_the_system(monkeypatch):
    monkeypatch.setattr(i18n, "system_language", lambda: "ru")
    assert i18n.resolve("auto") == "en"
    assert i18n.resolve(None) == "en"
    assert i18n.resolve("de") == "en"
    assert i18n.resolve("en") == "en"
    assert i18n.resolve("ru") == "ru"
    assert i18n.available_languages() == ("en", "ru")


def test_locale_fallback(monkeypatch):
    monkeypatch.setattr(i18n.sys, "platform", "linux")
    monkeypatch.setenv("LC_ALL", "ru_RU.UTF-8")
    assert i18n.system_language() == "ru"
    monkeypatch.setenv("LC_ALL", "en_\x55\x53.UTF-8")
    assert i18n.system_language() == "en"


def test_config_default_language(tmp_path):
    from sc_signature.config import Config
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"config_version": 3, "mode": "ship"}), encoding="utf-8")
    cfg = Config(p)
    assert cfg["language"] == "en"
    assert cfg["mode"] == "ship"
    assert cfg["diagnostics"]["help_improve"] is False


def test_prerelease_diagnostic_storage_requires_fresh_consent(tmp_path):
    from sc_signature.config import Config
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"config_version": 9, "diagnostics": {"save_failure_frames": True}}), encoding="utf-8")
    cfg = Config(p)
    assert cfg["diagnostics"] == {"help_improve": False}
    saved = json.loads(p.read_text(encoding="utf-8"))
    assert saved["diagnostics"] == {"help_improve": False}


def test_command_line_language_is_one_run_only(monkeypatch):
    from sc_signature import app, netguard
    cfg = {"language": "ru", "lan": {"enabled": True}, "telemetry": {"enabled": False}}
    seen = {}

    class FakeApp:
        def __init__(self, config, **kwargs):
            seen.update(kwargs)
        def run(self, **kwargs):
            seen["run"] = kwargs

    monkeypatch.setattr(app, "Config", lambda _path=None: cfg)
    monkeypatch.setattr(app, "App", FakeApp)
    monkeypatch.setattr(app.capture, "enable_dpi_awareness", lambda: None)
    monkeypatch.setattr(netguard, "single_instance", lambda: True)
    assert app.main(["--lang", "en"]) == 0
    assert cfg["language"] == "ru"
    assert seen["language_override"] == "en"
