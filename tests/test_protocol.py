"""The shared protocol samples (shared/protocol) are made by the PC code and are current; the apps
decode the same files in their own unit tests (docs/PROTOCOL.md)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "shared" / "protocol"


def load(name):
    return json.loads((P / f"{name}.json").read_text(encoding="utf-8"))


def test_samples_are_up_to_date():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_protocol_samples.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_every_documented_type_has_a_sample():
    doc = (ROOT / "docs" / "PROTOCOL.md").read_text(encoding="utf-8")
    types = {load(n)["type"] for n in ("challenge", "pair", "paired", "login", "hello", "status", "error_not_paired",
                                         "scan", "telemetry", "controls", "command", "command_result", "mode")}
    for t in types:
        assert f"`{t}`" in doc, t


def test_themes_file():
    t = json.loads((ROOT / "shared" / "themes.json").read_text(encoding="utf-8"))["themes"]
    ids = [x["id"] for x in t]
    assert ids[0] == "default" and "gatac" in ids and len(set(ids)) == len(ids)
    for x in t:
        styled = x["font"] or x["slant"] or x["segmented"] or x["chevrons"] or x["glow"]
        # cockpit styling only where checked against the owner's cockpit shots (Gatac so far)
        assert bool(styled) == x["verified"], x["id"]
    assert [x["id"] for x in t if x["verified"]] == ["gatac"]


def test_tab_is_decided_on_the_pc():
    from sc_signature.hub import Hub
    assert Hub.tab_for("scanning", "SCN", "ship") == "scanner"
    assert Hub.tab_for(None, "GUN", "ship") == "ship"
    assert Hub.tab_for(None, None, "on_foot") == "body"
    assert Hub.tab_for(None, None, "ship") == "ship"
    assert Hub.tab_for("scanning", None, "on_foot") == "body"   # leaving the seat wins


def test_pairing_vectors_are_current():
    """shared/pairing_vectors.json: the Android test and the iOS check compute the same numbers."""
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "make_pairing_vectors.py"), "--check"],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    from sc_signature import pairing as Pg
    v = json.loads((ROOT / "shared" / "pairing_vectors.json").read_text())
    for bad in v["not_codes"]:
        assert Pg.normalize_code(bad) is None
    assert [c["code"] for c in v["cases"]] == ["K7QM4XRT", "K7QM4XRT", "00111ZZZ"]   # O->0, I/L->1, case, dash
