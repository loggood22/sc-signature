"""Prepare the owner's RSI Fankit for the iPad app.

    python tools/fankit_prepare.py            # assets/fankit -> ios/FankitBundle/fankit

Input:  assets/fankit/  (the Fankit as downloaded by the owner; git-ignored)
Output: ios/FankitBundle/fankit/  (git-ignored; copied into the app as folder "fankit")
    manufacturers/<theme id>.png   original logo files, byte-for-byte copies (only renamed)
    made-by-the-community.png      original badge file, byte-for-byte copy
    models/<slug>.meshz            hologram geometry decoded from the OpenCTM files (raw-deflated)
    models.json                    [{"slug","name","theme","file","vertices","triangles"}]

Logos are copied unchanged on purpose: the Fankit terms forbid recolouring,
distorting or decorating them. Only the light-on-dark variants are used.

The .mesh format belongs to this project and is trivial (little-endian), stored raw-deflate compressed (.meshz):
    b"SCSM", uint32 vertex_count, uint32 triangle_count,
    float32[vertex_count*3] positions, uint32[triangle_count*3] indices
Positions are exactly the CTM vertices (MG2 decoding is lossless w.r.t. the
stored quantised data); normals are recomputed on the device.
"""
from __future__ import annotations

import json
import lzma
import re
import shutil
import struct
import sys
from pathlib import Path
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "fankit"
DST = ROOT / "ios" / "FankitBundle" / "fankit"

LOGOS = {
    "aegis": "AEGIS_DYNAMICS_WHITE.png",
    "anvil": "ANVIL_AEROSPACE_WHITE.png",
    "aopoa": "Aopoa_Logo_Main_Light.png",
    "argo": "Argo_Logo_Main_Light.png",
    "banu": "BANU_WHITE.png",
    "cnou": "CONSOLIDATED_OUTLAND_WHITE.png",
    "crusader": "CRUSADER_INDUSTRIES_WHITE.png",
    "drake": "DRAKE_INTERPLANETARY_WHITE.png",
    "esperia": "ESPERIA_GREY.png",
    "gatac": "Gatac_Logo_Main_Light.png",
    "kruger": "KRUGER_INTERGALACTIC_WHITE.png",
    "misc": "MISC_Logo_SecondaryMark_white.png",
    "mirai": "MISC_Mirai_Logo_IconMark_4k.png",
    "origin": "ORIGIN_JUMPWORKS_WHITE.png",
    "rsi": "RSI_WHITE.png",
    "tumbril": "TUMBRIL_WHITE.png",
    # greycat: no logo in the Fankit -> the app shows the name as text
}
BADGE = "MadeByTheCommunity_White.png"

MODEL_THEME = {  # first word of the holoviewer file name -> theme id
    "aegis": "aegis", "anvil": "anvil", "aopoa": "aopoa", "argo": "argo", "banu": "banu",
    "cnou": "cnou", "crusader": "crusader", "drake": "drake", "esperia": "esperia",
    "kruger": "kruger", "misc": "misc", "origin": "origin", "rsi": "rsi", "tumbril": "tumbril",
}

# --------------------------------------------------------------------------
# OpenCTM reader (RAW and MG2), after the OpenCTM 1.0.3 format specification
# --------------------------------------------------------------------------


class CTMError(ValueError):
    pass


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.d = data
        self.p = 0

    def take(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise CTMError("unexpected end of file")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def f32(self) -> float:
        return struct.unpack("<f", self.take(4))[0]

    def tag(self, expect: bytes) -> None:
        t = self.take(4)
        if t != expect:
            raise CTMError(f"expected {expect!r}, found {t!r}")

    def string(self) -> str:
        n = self.u32()
        return self.take(n).decode("utf-8", "replace")

    def packed_ints(self, count: int, size: int, signed: bool) -> List[int]:
        packed_size = self.u32()
        props = self.take(5)
        packed = self.take(packed_size)
        unpacked_size = count * size * 4
        # Wrap as an ".lzma" (LZMA_Alone) stream: props + 64-bit size + data.
        raw = lzma.decompress(props + struct.pack("<Q", unpacked_size) + packed, format=lzma.FORMAT_ALONE)
        if len(raw) != unpacked_size:
            raise CTMError("LZMA size mismatch")
        out = [0] * (count * size)
        cs = count * size
        for k in range(size):
            b0 = raw[k * count:(k + 1) * count]                    # most significant byte
            b1 = raw[cs + k * count:cs + (k + 1) * count]
            b2 = raw[2 * cs + k * count:2 * cs + (k + 1) * count]
            b3 = raw[3 * cs + k * count:3 * cs + (k + 1) * count]  # least significant byte
            for i in range(count):
                v = (b0[i] << 24) | (b1[i] << 16) | (b2[i] << 8) | b3[i]
                if signed:
                    v = -((v + 1) >> 1) if (v & 1) else (v >> 1)
                elif v >= 0x80000000:
                    v -= 0x100000000
                out[i * size + k] = v
        return out


def read_ctm(path: Path) -> Tuple[List[float], List[int], str]:
    """Return (positions xyz..., triangle indices, comment)."""
    r = _Reader(Path(path).read_bytes())
    r.tag(b"OCTM")
    version = r.u32()
    if version != 5:
        raise CTMError(f"unsupported OpenCTM version {version}")
    method = r.take(4)
    vcount, tcount, _uvmaps, _attrmaps, _flags = (r.u32() for _ in range(5))
    comment = r.string()
    if method == b"RAW\0":
        r.tag(b"INDX")
        idx = list(struct.unpack(f"<{tcount * 3}I", r.take(tcount * 12)))
        r.tag(b"VERT")
        pos = list(struct.unpack(f"<{vcount * 3}f", r.take(vcount * 12)))
        return pos, idx, comment
    if method != b"MG2\0":
        raise CTMError(f"unsupported compression {method!r}")

    r.tag(b"MG2H")
    vprec = r.f32()
    _nprec = r.f32()
    mn = [r.f32() for _ in range(3)]
    mx = [r.f32() for _ in range(3)]
    div = [r.u32() for _ in range(3)]
    size = [(mx[i] - mn[i]) / div[i] for i in range(3)]

    r.tag(b"VERT")
    iv = r.packed_ints(vcount, 3, signed=False)
    r.tag(b"GIDX")
    gidx = r.packed_ints(vcount, 1, signed=False)
    for i in range(1, vcount):
        gidx[i] += gidx[i - 1]

    pos = [0.0] * (vcount * 3)
    ydiv = div[0]
    zdiv = div[0] * div[1]
    prev_g, prev_dx = None, 0
    for i in range(vcount):
        g = gidx[i]
        gz, rem = divmod(g, zdiv)
        gy, gx = divmod(rem, ydiv)
        dx = iv[i * 3]
        if g == prev_g:
            dx += prev_dx
        pos[i * 3] = vprec * dx + gx * size[0] + mn[0]
        pos[i * 3 + 1] = vprec * iv[i * 3 + 1] + gy * size[1] + mn[1]
        pos[i * 3 + 2] = vprec * iv[i * 3 + 2] + gz * size[2] + mn[2]
        prev_g, prev_dx = g, dx

    r.tag(b"INDX")
    idx = r.packed_ints(tcount, 3, signed=False)
    for i in range(tcount):
        if i >= 1:
            idx[i * 3] += idx[(i - 1) * 3]
        idx[i * 3 + 2] += idx[i * 3]
        if i >= 1 and idx[i * 3] == idx[(i - 1) * 3]:
            idx[i * 3 + 1] += idx[(i - 1) * 3 + 1]
        else:
            idx[i * 3 + 1] += idx[i * 3]
    if idx and (min(idx) < 0 or max(idx) >= vcount):
        raise CTMError("triangle index out of range")
    return pos, idx, comment


def mesh_bytes(pos: List[float], idx: List[int]) -> bytes:
    v, t = len(pos) // 3, len(idx) // 3
    return (b"SCSM" + struct.pack("<II", v, t) + struct.pack(f"<{len(pos)}f", *pos)
            + struct.pack(f"<{len(idx)}I", *idx))


def write_mesh(path: Path, pos: List[float], idx: List[int]) -> None:
    """Raw deflate (no zlib header) = what Apple's NSData.decompressed(using: .zlib) reads."""
    import zlib
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    path.write_bytes(c.compress(mesh_bytes(pos, idx)) + c.flush())


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def main() -> int:
    for sub in ("manufacturers", "models"):
        if (DST / sub).exists():
            shutil.rmtree(DST / sub)
    for filename in ("made-by-the-community.png", "models.json", "06_Fankit_Agreement_2025_11_19.pdf", "08_Fankit_Guidelines.pdf"):
        (DST / filename).unlink(missing_ok=True)
    logos = SRC / "03_LOGOS"
    if not (logos / BADGE).is_file():
        print("No community badge in the source kit; no Fankit assets prepared.")
        return 0
    (DST / "manufacturers").mkdir(parents=True)
    (DST / "models").mkdir()
    for filename in ("06_Fankit_Agreement_2025_11_19.pdf", "08_Fankit_Guidelines.pdf"):
        shutil.copyfile(SRC / filename, DST / filename)
    for theme, fname in LOGOS.items():
        src = logos / fname
        if src.exists():
            shutil.copyfile(src, DST / "manufacturers" / f"{theme}.png")
        else:
            print("missing logo", fname)
    shutil.copyfile(logos / BADGE, DST / "made-by-the-community.png")
    index = []
    for ctm in sorted((SRC / "02_HOLOVIEWERS").glob("*.ctm")):
        name = ctm.stem
        try:
            pos, idx, comment = read_ctm(ctm)
        except (CTMError, lzma.LZMAError) as e:
            print("skip", ctm.name, e)
            continue
        s = slug(name)
        write_mesh(DST / "models" / f"{s}.meshz", pos, idx)
        theme = MODEL_THEME.get(name.split()[0].lower(), "default")
        index.append({"slug": s, "name": name, "theme": theme, "file": f"models/{s}.meshz",
                      "vertices": len(pos) // 3, "triangles": len(idx) // 3, "source_comment": comment})
        print(f"{name}: {len(pos) // 3} vertices, {len(idx) // 3} triangles")
    (DST / "models.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print("->", DST.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
