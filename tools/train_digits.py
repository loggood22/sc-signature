"""Build sc_signature/digits_model.npz from OFL fonts in tools/fonts (and only those).

    python tools/train_digits.py

Each font renders digit strings at several sizes, blurs and stroke weights on
a noisy dark background (like the scanner readout); the glyphs go through
exactly the program's segmentation, and every glyph becomes one sample.
The fonts used by the OCR tests (tests/fonts and the Windows/Mac system
fonts) are NOT used here, so the tests measure unseen fonts.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sc_signature.digits import features, segment  # noqa: E402

FONTS = sorted((ROOT / "tools" / "fonts").glob("*.ttf"))
STRINGS = ["0123456789", "9876543210", "1171", "4114"]   # extra 1s and 4s: the classic confusion
SIZES = [15, 20, 27, 36]
BLURS = [0.0, 0.6]
STROKES = [0, 1]


def load_font(font_path: Path, px: int, bold: bool = False):
    font = ImageFont.truetype(str(font_path), px)
    if bold:
        try:  # variable fonts: also learn a heavier instance (HUD digits are semi-bold)
            names = [n.decode() if isinstance(n, bytes) else n for n in font.get_variation_names()]
            for want in ("SemiBold", "Bold", "Medium"):
                if want in names:
                    font.set_variation_by_name(want)
                    break
        except Exception:
            pass
    return font


def render(text: str, font_path: Path, px: int, blur: float, stroke: int, seed: int, bold: bool = False) -> Image.Image:
    rnd = random.Random(seed)
    font = load_font(font_path, px, bold)
    w = int(px * 0.8 * len(text)) + 30
    h = int(px * 1.7)
    img = Image.new("RGB", (w, h), (8, 12, 18))
    d = ImageDraw.Draw(img)
    for _ in range(w * h // 45):
        x, y = rnd.randrange(w), rnd.randrange(h)
        c = rnd.randrange(20, 70)
        d.point((x, y), fill=(c, c, c + 10))
    col = rnd.choice([(150, 225, 235), (230, 230, 230), (120, 200, 255)])
    d.text((14, h // 2), text, font=font, fill=col, anchor="lm", stroke_width=stroke, stroke_fill=col)
    return img.filter(ImageFilter.GaussianBlur(blur)) if blur else img


def main() -> int:
    X, y = [], []
    skipped = 0
    seed = 0
    for f in FONTS:
        for px in SIZES:
            for blur in BLURS:
                for stroke in STROKES:
                    if stroke and px < 27:
                        continue  # a stroke on small text glues digits together; not how a HUD looks
                    for s in STRINGS:
                      for bold in ((False, True) if "Variable" in f.name else (False,)):
                        seed += 1
                        mask, boxes = segment(render(s, f, px, blur, stroke, seed, bold))
                        if len(boxes) != len(s):
                            skipped += 1
                            continue
                        for ch, b in zip(s, boxes):
                            X.append(features(mask, b))
                            y.append(int(ch))
    X = np.asarray(X, dtype=np.float16)
    y = np.asarray(y, dtype=np.int8)
    out = ROOT / "sc_signature" / "digits_model.npz"
    np.savez_compressed(out, X=X, y=y)
    print(f"{len(FONTS)} fonts, {len(y)} glyph samples, {skipped} renders skipped (segmentation mismatch)")
    print("->", out.relative_to(ROOT), f"{out.stat().st_size // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
