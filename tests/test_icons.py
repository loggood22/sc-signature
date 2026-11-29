"""The radar mark ships at every tray size and as one multi-size .ico (drawn by tools/icon/export.py)."""
from pathlib import Path

from PIL import Image

from sc_signature.app import TRAY_ICON_SIZES, tray_icon_image

ICONS = Path(__file__).resolve().parents[1] / "sc_signature" / "icons"


def test_tray_icon_is_drawn_for_each_scaling_step():
    for size in TRAY_ICON_SIZES:
        assert tray_icon_image(Image, size).size == (size, size)
    assert tray_icon_image(Image, 28).size == (28, 28)        # odd scaling: nearest larger art, resized once


def test_windows_icon_carries_small_and_large_art():
    sizes = Image.open(ICONS / "scsig.ico").info["sizes"]
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= set(sizes)
