"""Teach the digit reader the real HUD font from your own crops.

    python tools/teach_digits.py crop1.png 12680 crop2.png 8570 ...

Each crop must show exactly that number (whole number, digits only; a
separator in the picture is ignored). The glyphs are added to
digits_user.npz next to the program; those samples count more than the
shipped model. Run tools/ocr_probe.py on other crops afterwards to check.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sc_signature.config import app_dir  # noqa: E402
from sc_signature.digits import features, segment  # noqa: E402


def teach(pairs, out: Path) -> int:
    X, y = [], []
    for path, number in pairs:
        digits = "".join(ch for ch in str(number) if ch.isdigit())
        base = Image.open(path).convert("RGB")
        used = 0
        # The same crop at a few scales and blurs: the HUD text is not always the same size.
        for scale in (0.7, 0.85, 1.0, 1.25):
            for blur in (0.0, 0.6):
                img = base if scale == 1.0 else base.resize(
                    (max(4, round(base.width * scale)), max(4, round(base.height * scale))), Image.LANCZOS)
                if blur:
                    img = img.filter(ImageFilter.GaussianBlur(blur))
                mask, boxes = segment(img)
                if len(boxes) != len(digits):
                    continue
                for ch, b in zip(digits, boxes):
                    X.append(features(mask, b))
                    y.append(int(ch))
                used += 1
        if used:
            print(f"ok   {path}: {digits} ({used} variants)")
        else:
            print(f"skip {path}: could not split it into {len(digits)} digits ({digits})")
    if not X:
        return 0
    X = np.asarray(X, dtype=np.float16)
    y = np.asarray(y, dtype=np.int8)
    if out.exists():
        old = np.load(out)
        X = np.concatenate([old["X"], X])
        y = np.concatenate([old["y"], y])
    np.savez_compressed(out, X=X, y=y)
    print(f"{out}: {len(y)} taught glyphs")
    return len(y)


def main(argv) -> int:
    if len(argv) < 2 or len(argv) % 2:
        print(__doc__)
        return 2
    pairs = list(zip(argv[0::2], argv[1::2]))
    return 0 if teach(pairs, app_dir() / "digits_user.npz") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
