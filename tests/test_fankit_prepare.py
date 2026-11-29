"""OpenCTM reader used to turn the Fankit holoviewer models into hologram meshes."""
import importlib.util
import struct
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("fankit_prepare", ROOT / "tools" / "fankit_prepare.py")
fp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fp)


def raw_ctm(pos, idx, comment=b"test"):
    v, t = len(pos) // 3, len(idx) // 3
    head = b"OCTM" + struct.pack("<I", 5) + b"RAW\0" + struct.pack("<5I", v, t, 0, 0, 0)
    head += struct.pack("<I", len(comment)) + comment
    return head + b"INDX" + struct.pack(f"<{len(idx)}I", *idx) + b"VERT" + struct.pack(f"<{len(pos)}f", *pos)


def test_raw_roundtrip(tmp_path):
    pos = [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
    idx = [0, 1, 2, 0, 2, 3]
    f = tmp_path / "t.ctm"
    f.write_bytes(raw_ctm(pos, idx))
    p, i, c = fp.read_ctm(f)
    assert p == [float(x) for x in pos] and i == idx and c == "test"


def test_rejects_garbage(tmp_path):
    f = tmp_path / "x.ctm"
    f.write_bytes(b"NOPE" + b"\0" * 40)
    with pytest.raises(fp.CTMError):
        fp.read_ctm(f)


def test_mesh_file_is_raw_deflate(tmp_path):
    out = tmp_path / "m.meshz"
    fp.write_mesh(out, [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0], [0, 1, 2])
    raw = zlib.decompress(out.read_bytes(), -15)
    assert raw[:4] == b"SCSM" and struct.unpack("<II", raw[4:12]) == (3, 1)
    assert len(raw) == 12 + 9 * 4 + 3 * 4


KIT = ROOT / "assets" / "fankit" / "02_HOLOVIEWERS"


@pytest.mark.skipif(not KIT.exists(), reason="Fankit not present (it is not in the repository)")
def test_real_mg2_model_decodes_sanely():
    f = KIT / "Kruger P-52 Merlin.ctm"
    pos, idx, _ = fp.read_ctm(f)
    v = len(pos) // 3
    assert v > 1000 and len(idx) % 3 == 0
    assert 0 <= min(idx) and max(idx) < v
    xs, ys, zs = pos[0::3], pos[1::3], pos[2::3]
    ext = sorted([max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)])
    assert ext[0] > 0 and ext[2] / ext[0] < 20  # a ship, not a needle or a cloud of garbage
    # neighbouring triangles share vertices: decoded indices must be heavily reused
    assert len(set(idx)) > 0.5 * v


def test_missing_community_badge_removes_previous_generated_kit(tmp_path, monkeypatch):
    src, dst = tmp_path / "source", tmp_path / "generated"
    logos = src / "03_LOGOS"
    logos.mkdir(parents=True)
    (logos / next(iter(fp.LOGOS.values()))).write_bytes(b"new manufacturer")
    (dst / "manufacturers").mkdir(parents=True)
    (dst / "manufacturers" / "aegis.png").write_bytes(b"stale manufacturer")
    (dst / "made-by-the-community.png").write_bytes(b"stale badge")
    (dst / "models.json").write_text("[]")
    monkeypatch.setattr(fp, "SRC", src)
    monkeypatch.setattr(fp, "DST", dst)
    assert fp.main() == 0
    assert not list(dst.iterdir())
    assert (logos / next(iter(fp.LOGOS.values()))).is_file()
