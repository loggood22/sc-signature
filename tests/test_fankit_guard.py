"""25.11: APKs 0.5.0 and 0.5.1 shipped without the RSI Fankit (it is not in git) - no manufacturer logos.
tools/check_fankit.py now stops both builds; these tests keep the guard and its wiring honest."""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_fankit as C  # noqa: E402


def make_source(root, skip=()):
    folder = root / "ios" / "FankitBundle" / "fankit"
    for name in set(C.expected_app() + C.expected_pc()) - set(skip):
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")
    return root


def test_source_folder_complete_or_named_missing(tmp_path, capsys):
    assert C.main(["source", str(make_source(tmp_path / "ok"))]) == 0
    assert C.main(["source", str(make_source(tmp_path / "bad", skip=["manufacturers/drake.png"]))]) == 1
    assert "manufacturers/drake.png" in capsys.readouterr().err
    assert C.main(["source", str(tmp_path / "empty")]) == 1          # a git worktree / archive: no folder at all


def test_apk_without_fankit_fails(tmp_path):
    good, bad = tmp_path / "good.apk", tmp_path / "bad.apk"
    with zipfile.ZipFile(good, "w") as z:
        for name in C.expected_app():
            z.writestr("assets/fankit/" + name, b"x")
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("classes.dex", b"x")
    assert C.main(["apk", str(good)]) == 0 and C.main(["apk", str(bad)]) == 1


def test_pc_dist_without_fankit_fails(tmp_path):
    ok = tmp_path / "ok" / "_internal" / "fankit"
    for name in C.expected_pc():
        (ok / name).parent.mkdir(parents=True, exist_ok=True)
        (ok / name).write_bytes(b"x")
    assert C.main(["dist", str(tmp_path / "ok")]) == 0
    assert C.main(["dist", str(tmp_path / "nothing")]) == 1


def test_both_builds_run_the_guard_before_and_after():
    apk = (ROOT / "tools" / "build_apk.sh").read_text(encoding="utf-8")
    assert apk.index("check_fankit.py\" source") < apk.index("assembleRelease") < apk.index("check_fankit.py\" apk")
    ps = (ROOT / "packaging" / "windows" / "build.ps1").read_text(encoding="utf-8-sig")
    assert ps.index("check_fankit.py source") < ps.index("PyInstaller --noconfirm") < ps.index("check_fankit.py dist") \
        < ps.index("Inno Setup failed")
    # the app lists match what the builds take: the PC spec takes the badge and the notices
    spec = (ROOT / "packaging" / "windows" / "SCSignature.spec").read_text(encoding="utf-8")
    assert "made-by-the-community.png" in spec and '*.pdf' in spec
