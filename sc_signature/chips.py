"""The signature chips above the crosshair.

Star Citizen 4.10 draws a row of small chips just above the crosshair: a
lilac, semi-transparent rounded box, a purple icon on the left and white
digits with a thousands comma on the right (seen on a real 5120x1440 shot:
three chips, icons heat-lines / lightning / rhombus-with-arrows).

find_chips() locates the row inside the captured area, splits it into chips,
reads every number on its own (separator dropped) and tells the icons apart
with templates cut from the real screenshot.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from .digits import _otsu, features, segment_mask

ICON_NAMES = {"pin": "Scan", "ir": "IR", "em": "EM", "cs": "CS", "?": "?"}
SIGNATURE_ICON = "pin"   # the scan result chip (location-pin icon); IR/EM/CS chips are the target's emissions
CHIP_SCALE = 4          # chips are small (digits ~13 px at 1440p): enlarge before reading


@dataclass
class Chip:
    box: Tuple[int, int, int, int]          # x0, y0, x1, y1 inside the captured area
    icon: str = "?"                          # ir | em | cs | ?
    icon_distance: float = 9.0
    value: Optional[int] = None
    info: Dict = field(default_factory=dict)

    def as_dict(self) -> Dict:
        return {"icon": self.icon, "label": ICON_NAMES.get(self.icon, "?"), "value": self.value,
                "x": (self.box[0] + self.box[2]) // 2}


def chip_mask(a: np.ndarray) -> np.ndarray:
    """Lilac chip background, its purple icon and its white digits."""
    r, g, b = a[..., 0].astype(int), a[..., 1].astype(int), a[..., 2].astype(int)
    # lilac/violet: blue clearly above green AND red not far below green
    # (the sky/space behind can be blue too, but there red is far below green)
    # (chip pixels seen: (80,104,176) (94,84,167) (89,120,166); sky behind: (45,94,126) (52,89,96))
    lilac = (b - g > 35) & (b > 120) & (b - r > 20) & (r > 65)
    white = a.min(axis=2) > 200
    return lilac | white


def _runs(flags: np.ndarray) -> List[Tuple[int, int]]:
    out, start = [], None
    for i, f in enumerate(flags.tolist() + [False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append((start, i))
            start = None
    return out


def locate(a: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Chip rectangles (x0, y0, x1, y1), left to right.

    A chip is one solid blob of lilac+icon+digits: wide (>= 1.8 x its height),
    well filled (>= 55 % of its box) and at least 8 px high. HUD text in the
    same colour (e.g. UNKNOWN labels) breaks into letters and is ignored."""
    from .digits import _components
    m = chip_mask(a)
    if not m.any():
        return []
    # close one-pixel gaps (antialiased edges) so a chip is one blob
    closed = m.copy()
    closed[:, 1:] |= m[:, :-1]
    closed[1:, :] |= m[:-1, :]
    out = []
    for x0, y0, x1, y1, area in _components(closed):
        w, h = x1 - x0, y1 - y0
        if h >= 8 and w >= 1.8 * h and w <= 12 * h and area >= 0.55 * w * h:
            out.append((x0, y0, x1, y1))
    out.sort(key=lambda b: b[0])
    return out


def _enlarge(a: np.ndarray, k: int) -> np.ndarray:
    im = Image.fromarray(a.astype(np.uint8))
    return np.asarray(im.resize((im.width * k, im.height * k), Image.LANCZOS))


def split_chip(rgb: np.ndarray) -> Tuple[np.ndarray, np.ndarray, int]:
    """(digit ink mask, icon mask, x where the digits start) for one enlarged chip.

    Digits are white (bright and not purple); the icon is bright purple and
    sits at the left. Everything right of the icon that is white is digits."""
    r, g, b = rgb[..., 0].astype(int), rgb[..., 1].astype(int), rgb[..., 2].astype(int)
    mins = rgb.min(axis=2)
    t = max(150, _otsu(np.bincount(mins.ravel(), minlength=256).tolist()))
    white = (mins > t) & (b - g < 35)
    # icon: bright violet (seen (207,194,255) (202,173,255) (185,151,255)); the chip background
    # can be bright blue too ((88,107,201)), so the icon must also be high in red
    icon = (b > 215) & (r > 140) & (b - g > 30) & ~white
    h = rgb.shape[0]
    icon_cols = icon.sum(axis=0) >= max(2, h // 20)
    runs = _runs(icon_cols)
    merged: List[List[int]] = []
    for a0, a1 in runs:
        if merged and a0 - merged[-1][1] <= max(3, h // 8):
            merged[-1][1] = a1
        else:
            merged.append([a0, a1])
    width = rgb.shape[1]
    # the icon is the first purple block in the left half
    icon_end = 0
    if merged and merged[0][0] < width // 2:
        icon_end = merged[0][1]
    start = icon_end + max(2, h // 12) if icon_end else 0
    digits = white.copy()
    digits[:, :start] = False
    icon_mask = icon.copy()
    icon_mask[:, icon_end:] = False
    return digits, icon_mask, start


class IconTemplates:
    def __init__(self, X: np.ndarray, labels: List[str]) -> None:
        self.X = X.astype(np.float32)
        self.labels = labels

    @classmethod
    def load(cls, path: Path) -> Optional["IconTemplates"]:
        if not Path(path).exists():
            return None
        d = np.load(path, allow_pickle=False)
        return cls(d["X"], [str(x) for x in d["labels"]])

    def classify_margin(self, icon_mask: np.ndarray, max_d: float = 0.8, margin: float = 0.25) -> Tuple[str, float]:
        """A washed-out icon (a bright patch behind a transparent chip): the nearest kind, if it is clearly
        nearer than every other kind - the shape decides, not a fixed distance."""
        ys, xs = np.nonzero(icon_mask)
        if len(xs) < 10:
            return "?", 9.0
        f = features(icon_mask, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        d = np.linalg.norm(self.X - f, axis=1)
        best: Dict[str, float] = {}
        for lab, dist in zip(self.labels, d.tolist()):
            best[lab] = min(best.get(lab, 9.0), dist)
        ranked = sorted(best.items(), key=lambda kv: kv[1])
        if ranked[0][1] < max_d and (len(ranked) < 2 or ranked[1][1] - ranked[0][1] >= margin):
            return ranked[0][0], ranked[0][1]
        return "?", ranked[0][1]

    def classify(self, icon_mask: np.ndarray) -> Tuple[str, float]:
        ys, xs = np.nonzero(icon_mask)
        if len(xs) < 10:
            return "?", 9.0
        f = features(icon_mask, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
        d = np.linalg.norm(self.X - f, axis=1)
        i = int(d.argmin())
        return (self.labels[i] if d[i] < 0.55 else "?"), float(d[i])


def icon_feature(icon_mask: np.ndarray) -> Optional[np.ndarray]:
    ys, xs = np.nonzero(icon_mask)
    if len(xs) < 10:
        return None
    return features(icon_mask, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


def default_icon_path() -> Path:
    from .config import bundled_dir
    p = bundled_dir() / "sc_signature" / "icons.npz"
    return p if p.exists() else Path(__file__).resolve().parent / "icons.npz"


# --------------------------------------------------------------------------- background-proof path
#
# The chip box is semi-transparent: over a bright rock, the sun or a lit hangar its lilac merges with what
# is behind, and the colour-blob search above loses it (live 22.11: Torite 19500 / 7800 never read while
# the scanned rock - painted bright blue by the game - was behind the chip). The digits and the icon are
# not: they are drawn bright on top. So this path finds the chip by its OWN text - white glyphs brighter
# than their immediate surroundings (a local top-hat, not a global threshold) in one row, with a violet
# icon on the left - and reads the digits with several binarizations that vote.

MIN_SIGNATURE = 1000     # the smallest signature of anything is 1,700 (wreck debris S); a smaller pin reading is a misread
MIN_GLYPH_CONF = 0.65    # every glyph: its nearest real glyphs agree by this margin, or the reading is dropped
TOPHAT_K = 9            # native px; wider than a digit stroke (2-4 px at 1440p), narrower than the box


def _minmax(a: np.ndarray, k: int, fn) -> np.ndarray:
    """Separable min / max filter with a k x k square (edges padded)."""
    from numpy.lib.stride_tricks import sliding_window_view
    r = k // 2
    p = np.pad(a, ((0, 0), (r, r)), mode="edge")
    a = fn(sliding_window_view(p, k, axis=1), axis=2)
    p = np.pad(a, ((r, r), (0, 0)), mode="edge")
    return fn(sliding_window_view(p, k, axis=0), axis=2)


def tophat(ch: np.ndarray, k: int) -> np.ndarray:
    """What is brighter than its k-neighbourhood background (thin bright strokes)."""
    ch = ch.astype(np.int16)
    opened = _minmax(_minmax(ch, k, np.min), k, np.max)
    return (ch - opened).astype(np.int16)


def _hsv(a: np.ndarray):
    f = a.astype(np.float32)
    mx, mn = f.max(axis=2), f.min(axis=2)
    d = mx - mn + 1e-6
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    return h, d / (mx + 1e-6), mx


def violet_mask(a: np.ndarray) -> np.ndarray:
    """The chip icons: bright violet (hue 240-290: blue with red above green). Seen (207,194,255)
    (202,173,255) (185,151,255). The chip box itself is bluer (hue ~225), a scanned rock ~205."""
    h, s, v = _hsv(a)
    return (h >= 240) & (h <= 290) & (s >= 0.15) & (v >= 170)


def _side_min(a: np.ndarray, r: int, axis: int, side: int) -> np.ndarray:
    """Min over the r pixels on one side (side -1: left / up, +1: right / down) of every pixel."""
    from numpy.lib.stride_tricks import sliding_window_view
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r, 0) if side < 0 else (0, r)
    p = np.pad(a, pad, mode="edge")
    w = sliding_window_view(p, r, axis=axis).min(axis=-1)
    if side < 0:      # windows ending just before the pixel
        return np.take(w, range(0, a.shape[axis]), axis=axis)
    return np.take(w, range(1, a.shape[axis] + 1), axis=axis)


def lum(a: np.ndarray) -> np.ndarray:
    """Brightness only (Rec. 601 luma): no hue anywhere in the chip search - the HUD colour (and the chip's)
    depends on the ship's maker (owner 22.11: "the violet box is only on this ship")."""
    f = a.astype(np.int32)
    return ((299 * f[..., 0] + 587 * f[..., 1] + 114 * f[..., 2]) // 1000).astype(np.int16)


def stroke_ink(L: np.ndarray, k: int = TOPHAT_K, floor: int = 40) -> np.ndarray:
    """Glyph ink on a brightness plane: a thin stroke brighter than BOTH its sides within k/2 (left and right,
    or above and below). The edge of a bright background around the chip has the dark box on one side only,
    so it is not ink (that is what a plain top-hat got wrong over the sun). For dark digits on a light box the
    caller passes the inverted plane."""
    L = L.astype(np.int16)
    r = max(2, k // 2)
    lim = L - floor
    horiz = (_side_min(L, r, 1, -1) <= lim) & (_side_min(L, r, 1, 1) <= lim)
    vert = (_side_min(L, r, 0, -1) <= lim) & (_side_min(L, r, 0, 1) <= lim)
    return horiz | vert


@dataclass
class Anchor:
    box: Tuple[int, int, int, int]          # the chip, inside the captured area
    digits_x: int                           # where its digits start
    row: Tuple[int, int, int, int]          # the digits: x0, y0, x1, y1
    icon_mask: np.ndarray                   # the icon, in box coordinates (relative to the box's own colour)
    polarity: int = 1                       # 1: digits brighter than the box, -1: darker
    box_end: int = 0                        # the box's right edge (nothing at or past it is a digit)
    icon_alt: Optional[np.ndarray] = None   # the icon by its own surroundings (top-hat), box coordinates


def _rows(ink: np.ndarray) -> List[Tuple[int, int, int, int]]:
    """Rows of >= 3 digit-sized glyphs of an ink mask: (x0, y0, x1, y1)."""
    from .digits import _components
    glyphs = []
    for x0, y0, x1, y1, area in _components(ink):
        h, w = y1 - y0, x1 - x0
        if 7 <= h <= 40 and w <= 6 * h and area >= 6:     # touching digits come as one wide piece
            glyphs.append((x0, y0, x1, y1))
    glyphs.sort()
    rows: List[List[Tuple[int, int, int, int]]] = []
    for g in glyphs:
        h = g[3] - g[1]
        cy = (g[1] + g[3]) / 2
        for row in rows:
            last = row[-1]
            lh = last[3] - last[1]
            # digits stand on one baseline; a speck or a debris stroke touching one can make it taller
            if abs(g[3] - last[3]) <= 0.25 * min(h, lh) and max(h, lh) <= 1.6 * min(h, lh) \
                    and -2 <= g[0] - last[2] <= 1.0 * min(h, lh):
                row.append(g)
                break
        else:
            rows.append([g])

    def count(row):
        return sum(max(1, int(round((g[2] - g[0]) / (0.75 * (g[3] - g[1]))))) for g in row)

    def trim(row):
        """Over a bright background the icon also shows thin bright lines and joins the row from the left:
        it is taller than the digits and stands further off than digits stand from each other."""
        while len(row) >= 2:
            hs = sorted(g[3] - g[1] for g in row[1:])
            med = hs[len(hs) // 2]
            first, nxt = row[0], row[1]
            if (first[3] - first[1]) > 1.15 * med or nxt[0] - first[2] > 0.65 * med:
                row = row[1:]
            else:
                break
        return row
    rows = [trim(r) for r in rows]
    return [(r[0][0], min(g[1] for g in r), r[-1][2], max(g[3] for g in r)) for r in rows if count(r) >= 3]


def anchors(a: np.ndarray) -> List[Anchor]:
    """Chips found by their own content, whatever is behind them: a row of digits (thin white strokes) and,
    just left of it, an icon that stands out from the chip's OWN colour - the colour between the digits.
    Nothing here compares with the background behind the chip."""
    from .digits import _components
    H, W = a.shape[:2]
    f = a.astype(np.int16)
    out: List[Anchor] = []
    base = lum(a)
    # light digits first; dark digits on a light box only when no chip has light ones; a faint chip (over the
    # sun or a white rock the box is nearly as bright as its digits) only when nothing was found at all
    for floor in (40, 20):
        for polarity in (1, -1):
            if out:
                return out
            L = base if polarity == 1 else (255 - base)
            ink = stroke_ink(L, floor=floor)
            for an in _anchors_in(a, f, L, ink, polarity, H, W, _components):
                if not any(_overlaps(an.box, o.box) for o in out):
                    out.append(an)
    return out


MAX_ROWS = 8      # digit rows checked per area, nearest the middle first (the chips sit above the crosshair)


def _anchors_in(a, f, L, ink, polarity, H, W, _components) -> List[Anchor]:
    out: List[Anchor] = []
    rows = sorted(_rows(ink), key=lambda r: abs((r[0] + r[2]) / 2 - W / 2))[:MAX_ROWS]
    for rx0, ry0, rx1, ry1 in rows:
        rh = ry1 - ry0
        band = f[ry0:ry1, rx0:rx1].reshape(-1, 3)
        between = ~ink[ry0:ry1, rx0:rx1].reshape(-1)
        if between.sum() < 10:
            continue
        own = np.median(band[between], axis=0)
        # the row may have stopped early (a digit touched by debris, two digits in one piece): the digits go
        # on to the right as pieces inside the row's band (clipped to it, so debris above or below does not
        # matter) with gaps shorter than a digit. The chip's own edge is not a digit: a straight line that goes
        # on well above AND below the band. (The box itself is no guide: it is three-quarters transparent.)
        lo, hi = max(0, int(ry0 - 0.15 * rh)), min(H, int(ry1 + 0.15 * rh) + 1)
        up0, dn1 = max(0, int(ry0 - 0.7 * rh)), min(H, int(ry1 + 0.7 * rh) + 1)
        x_end = rx1
        # (a fainter stroke threshold here: what is behind a transparent chip changes along it, a brighter
        # patch behind the last digits makes them stand out less)
        wx_1 = min(W, rx1 + 5 * rh)
        near = np.zeros((H, W), dtype=bool)
        near[up0:dn1, rx1:wx_1] = stroke_ink(L[up0:dn1, max(0, rx1 - rh):wx_1], floor=20)[:, rx1 - max(0, rx1 - rh):]
        for c in sorted(_components(near[lo:hi, rx1:wx_1])):
            c0, c1 = rx1 + c[0], rx1 + c[2]
            if c0 - x_end > 0.9 * rh:
                break
            if (c[3] - c[1]) < 0.5 * rh:
                continue                                   # a comma or a speck
            if (c1 - c0) <= 0.35 * rh and near[up0:lo, c0:c1].any(axis=1).sum() >= 0.4 * rh \
                    and near[hi:dn1, c0:c1].any(axis=1).sum() >= 0.4 * rh:
                break                                      # the box's edge
            x_end = max(x_end, c1)
        rx1 = x_end
        box_end = rx1
        between = ~ink[ry0:ry1, rx0:rx1].reshape(-1)
        own_l = float(np.median(L[ry0:ry1, rx0:rx1].reshape(-1)[between]))
        wx0, wx1 = max(0, int(rx0 - 2.4 * rh)), max(0, int(rx0 - 0.2 * rh))
        wy0, wy1 = max(0, int(ry0 - 0.5 * rh)), min(H, int(ry1 + 0.45 * rh))
        if wx1 - wx0 < rh:
            continue
        win = f[wy0:wy1, wx0:wx1]
        diff = np.abs(win - own).max(axis=2)
        brighter = L[wy0:wy1, wx0:wx1] - own_l               # "brighter" in the digits' direction
        # how far the digits stand out of this box sets the scale: over the sun everything on the chip is
        # compressed toward white, the icon included
        inks = L[ry0:ry1, rx0:rx1].reshape(-1)[~between]
        step = float(np.median(inks)) - own_l if inks.size else 60.0
        step = max(20.0, min(step, 120.0))
        m_own = (diff >= 0.6 * step) & (brighter >= 0.35 * step)
        # the icon also stands out of its OWN surroundings (a top-hat wider than the icon): that holds where
        # the background behind the icon differs from the one behind the digits (a lit stripe, a rock edge)
        k = int(2.2 * rh) | 1
        Lw = L[max(0, wy0 - rh):min(H, wy1 + rh), max(0, wx0 - rh):min(W, wx1 + rh)]
        th = tophat(Lw, k)[wy0 - max(0, wy0 - rh):wy0 - max(0, wy0 - rh) + (wy1 - wy0),
                           wx0 - max(0, wx0 - rh):wx0 - max(0, wx0 - rh) + (wx1 - wx0)]
        m_top = th >= 0.35 * step
        found = None
        for m in (m_own, m_top):
            got = _icon_in(m, rh, _components)
            if got is not None:
                found = (m, got)
                break
        if found is None:
            continue
        m, (cx0, cy0, cx1, cy1, parts) = found
        ix0, iy0, ix1, iy1 = wx0 + cx0, wy0 + cy0, wx0 + cx1, wy0 + cy1
        pad = max(2, int(round(0.45 * rh)))
        box = (max(0, ix0 - pad), max(0, min(iy0, ry0) - pad), min(W, rx1 + pad), min(H, max(iy1, ry1) + pad))
        icon = np.zeros((box[3] - box[1], box[2] - box[0]), dtype=bool)
        keep = np.zeros_like(m)
        for c in parts:
            keep[c[1]:c[3], c[0]:c[2]] |= m[c[1]:c[3], c[0]:c[2]]
        icon[iy0 - box[1]:iy1 - box[1], ix0 - box[0]:ix1 - box[0]] = keep[cy0:cy1, cx0:cx1]
        alt = None
        if m is m_own:                                  # the other mask too, for the icon templates
            got = _icon_in(m_top, rh, _components)
            if got is not None:
                alt = np.zeros_like(icon)
                a0_, b0_, a1_, b1_, parts2 = got
                kk = np.zeros_like(m_top)
                for c in parts2:
                    kk[c[1]:c[3], c[0]:c[2]] |= m_top[c[1]:c[3], c[0]:c[2]]
                ys, xs = np.nonzero(kk)
                ys, xs = ys + wy0 - box[1], xs + wx0 - box[0]
                ok = (ys >= 0) & (ys < alt.shape[0]) & (xs >= 0) & (xs < alt.shape[1])
                alt[ys[ok], xs[ok]] = True
        out.append(Anchor(box, rx0, (rx0, ry0, rx1, ry1), icon, polarity, max(rx1, box_end), alt))
    return out


def _icon_in(m: np.ndarray, rh: int, _components):
    """The icon in a mask of the window left of the digits: the biggest piece plus the pieces under its
    columns (the pin and its base). None when nothing icon-sized is there."""
    allc = _components(m)
    comps = [c for c in allc if c[4] >= 0.25 * rh * rh]
    if not comps:
        return None
    main = max(comps, key=lambda c: c[4])
    parts = [c for c in allc if c[4] >= 0.05 * rh * rh
             and min(c[2], main[2]) - max(c[0], main[0]) >= 0.5 * min(c[2] - c[0], main[2] - main[0])]
    cx0, cy0 = min(c[0] for c in parts), min(c[1] for c in parts)
    cx1, cy1 = max(c[2] for c in parts), max(c[3] for c in parts)
    if (cx1 - cx0) > 2.0 * rh or (cy1 - cy0) < 0.9 * rh:     # not an icon: a bright patch / a speck
        return None
    return cx0, cy0, cx1, cy1, parts


def anchor_boxes(a: np.ndarray) -> List[Tuple[int, int, int, int]]:
    return [x.box for x in anchors(a)]


def _overlaps(b, c) -> bool:
    ix = min(b[2], c[2]) - max(b[0], c[0])
    iy = min(b[3], c[3]) - max(b[1], c[1])
    if ix <= 0 or iy <= 0:
        return False
    return ix * iy >= 0.3 * min((b[2] - b[0]) * (b[3] - b[1]), (c[2] - c[0]) * (c[3] - c[1]))


def digit_masks(big: np.ndarray, start: int, band: Optional[Tuple[int, int, int]] = None,
                polarity: int = 1) -> List[Tuple[str, np.ndarray]]:
    """Several binarizations of the digit part of an enlarged chip, on brightness only. With `band` (rows
    y0..y1 and the end x1 of the digits, known when the chip was found by its own text) everything happens
    INSIDE the chip, relative to the chip's own level - what is behind the chip takes no part:
      white: Otsu inside the band;
      own50 / own65: beyond the chip's own level (median between the digits) by 50 / 65 % of the strongest
                     strokes;
      local50 / local65: the same against the local level (top-hat), for a chip over a gradient.
    polarity -1: digits darker than the box (the plane is inverted)."""
    inside = np.zeros(big.shape[:2], dtype=bool)
    if band is not None:
        y0, y1, x1 = band
        inside[max(0, y0):max(0, y1), start:max(start, x1)] = True
    else:
        inside[:, start:] = True
    L = lum(big)
    if polarity < 0:
        L = 255 - L
    out = []
    if band is not None and inside.any():
        vals = L[inside]
        own = float(np.median(vals))
        top = float(np.percentile(vals, 99))
        # the digits' own colour, learnt on the spot from the strongest strokes (any HUD colour): bright
        # debris of another colour inside the box (cyan rock specks, 22.11) is not part of a digit
        strong = inside & (L >= own + 0.8 * (top - own))
        if strong.sum() >= 20:
            ink_rgb = np.median(big[strong].astype(np.int16), axis=0)
            inside = inside & (np.abs(big.astype(np.int16) - ink_rgb).max(axis=2) <= 80)
            vals = L[inside]
        t = _otsu(np.bincount(np.clip(vals, 0, 255).astype(np.int64), minlength=256).tolist())
        if top - own >= 12:                            # faint chips too (over the sun the step is ~30)
            for f in (0.65, 0.5):
                out.append((f"own{int(f * 100)}", inside & (L >= own + f * (top - own))))
        out.append(("white", inside & (L > t)))
    else:
        dmask, _, _ = split_chip(big)
        out.append(("white", dmask & inside))
    th = tophat(L, TOPHAT_K * CHIP_SCALE | 1)
    th = np.where(inside, th, 0)
    top = float(np.percentile(th[th > 0], 99)) if (th > 0).any() else 0.0
    if top >= 12:
        for f in (0.65, 0.5):
            out.append((f"local{int(f * 100)}", th >= f * top))
    return out


def comma_ok(mask: np.ndarray, boxes) -> bool:
    """The game writes every number of four or more digits with thousands commas (2,000 / 11,700): exactly one
    comma per thousand, three digits right of each. A reading that splits or merges glyphs, or takes the
    chip's edge for a "1", breaks this - a guard against wrong values (owner's rule: the N,NNN format)."""
    from .digits import _components
    if not boxes:
        return False
    hmax = max(b[3] - b[1] for b in boxes)
    base = max(b[3] for b in boxes)
    x_first, x_last = boxes[0][0], boxes[-1][2]
    commas = []
    for x0, y0, x1, y1, area in _components(mask):
        h = y1 - y0
        if h < 0.5 * hmax and y1 >= base - 0.15 * hmax and y0 > base - 0.6 * hmax and x_first < x0 and x1 < x_last \
                and area >= 0.01 * hmax * hmax and not any(b[0] <= (x0 + x1) / 2 < b[2] for b in boxes):
            commas.append((x0 + x1) / 2)
    need = (len(boxes) - 1) // 3                      # 1,234 / 12,345 / 123,456: one comma per thousand
    if need and not commas:
        # the comma can touch a neighbouring digit and become part of it: then that digit (the last before
        # the comma or the first after it) reaches below the baseline of the others, or the comma's place
        # is still the widest gap, right before the last three digits
        if need != 1:
            return False
        at = len(boxes) - 4
        bottoms = sorted(b[3] for b in boxes)
        base_med = bottoms[len(bottoms) // 2]
        below = [i for i, b in enumerate(boxes) if b[3] - base_med >= 0.08 * hmax]
        if below:
            return below in ([at], [at + 1])
        gaps = [boxes[i + 1][0] - boxes[i][2] for i in range(len(boxes) - 1)]
        others = sorted(g for i, g in enumerate(gaps) if i != at)
        return gaps[at] >= max(2, 1.3 * (others[len(others) // 2] if others else 0)) and gaps[at] == max(gaps)
    if len(commas) != need:
        return False
    for cx in commas:
        if sum(1 for b in boxes if b[0] > cx) % 3 != 0:
            return False
    return True


def _table_repair(value: Optional[int], plausible) -> Optional[int]:
    """Keep exact table values; otherwise allow one unambiguous HUD digit correction.

    A translucent chip over ship geometry can add a middle bar to ``0`` (7200 -> 7280/7208) or
    make it look fully closed (11700 -> 11780).  The scanner's domain is finite, so an impossible
    reading may be repaired only when exactly one single-glyph correction is a real signature.
    """
    if value is None or plausible is None or plausible(value):
        return value
    from .ocr import repairs
    raw = str(value)
    # This repair exists only for the observed translucent-background 0/8 confusion.  Broad one-digit
    # guessing changed a real 48,000 into 18,000 on a tester's frame, which is worse than no answer.
    fixed = {candidate for candidate in repairs(value) if plausible(candidate)
             and any(a != b and {a, b} <= {"0", "8"} for a, b in zip(raw, str(candidate)))}
    return fixed.pop() if len(fixed) == 1 else None


def _grouped_number(text: str) -> Optional[int]:
    """A single complete HUD numeral, optionally flanked by punctuation from the icon."""
    match = re.fullmatch(r"[^\w]*([1-9][0-9]{0,2}(?:[, ][0-9]{3}){1,2})[^\w]*", text.strip())
    return int(match[1].replace(",", "").replace(" ", "")) if match else None


def _windows_pin_number(img, box, engine) -> Optional[int]:
    """Read the complete original plate with margin. Windows often transcribes the pin itself."""
    from PIL import ImageOps
    x, y, right, bottom = box
    pad = max(2, round((bottom - y) * 0.10))
    crop = img.crop((max(0, x - pad), max(0, y - pad),
                     min(img.width, right + pad), min(img.height, bottom + pad)))
    zoom = 4
    crop = crop.resize((crop.width * zoom, crop.height * zoom), Image.Resampling.BICUBIC)
    crop = ImageOps.expand(crop, border=2 * zoom, fill="white")
    words = sorted(engine.read_words(crop), key=lambda word: word.x0)
    if not words:
        return None
    # Ignore one isolated mark only if Windows places its entire box in the icon
    # compartment. A prefix touching the digit band must participate in validation.
    if (len(words) > 1 and len(words[0].text.strip()) == 1 and
            words[0].x1 <= (pad + (bottom - y) * 0.87 + 2) * zoom):
        words = words[1:]
    return _grouped_number(" ".join(word.text for word in words))


def read_digits(big: np.ndarray, start: int, digits, engine=None, info: Optional[Dict] = None,
                band: Optional[Tuple[int, int, int]] = None, polarity: int = 1, plausible=None):
    """(value or None, votes). Each binarization is one vote of the own digit reader (taught glyphs: 1.5).
    A value needs >= 2 votes and no rival with >= 2 - an unread number is shown as such, a wrong one would be
    shown as a fact. Three agreeing votes end the count early (a rival can no longer outvote them). The OCR
    engine is asked only when the own reader did not decide (a second voice in doubt, not a first one)."""
    from .digits import segment_mask
    votes: Dict[int, float] = {}
    masks = digit_masks(big, start, band, polarity)

    families: Dict[int, set] = {}
    geometric_reads: Dict[int, set] = {}
    raw_table_reads = set()

    def decided():
        """>= 2 votes from >= 2 different kinds of mask (masks of one kind fail together), no rival with 2,
        and at least twice the votes of all other readings together (a chip that reads differently every
        time is not read)."""
        if not votes:
            return None
        ranked = sorted(votes.items(), key=lambda kv: -kv[1])
        top, score = ranked[0]
        rest = sum(n for _, n in ranked[1:])
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        if score >= 2 and second < 2 and score >= 2 * rest and len(families.get(top, ())) >= 2:
            return top
        return None
    for name, m in masks:
        if digits is None:
            break
        mm, boxes = segment_mask(m)
        v, conf, text = digits.read_mask(mm, boxes)
        taught = bool(getattr(digits, "last_taught", False))
        if (v is not None and conf >= MIN_GLYPH_CONF and len(text) == len(boxes)
                and plausible is not None and plausible(v)):
            raw_table_reads.add(v)
        complete = v is not None and len(text) == len(boxes) and comma_ok(mm, boxes)
        if complete and conf >= 0.85:
            geometric_reads.setdefault(v, set()).add(name.rstrip("0123456789"))
        if v is not None and not complete:
            raw = v
            # A bright object can cross one HUD glyph and turn the 7 in 11,700 into a 1. Keep the
            # comma guard, but allow the same unambiguous one-glyph repair used by the plain reader
            # when it yields exactly one real signature-table multiple.
            fixed = set()
            if plausible is not None and raw >= 7000:
                from .ocr import repairs
                fixed = {r for r in repairs(raw) if plausible(r)}
            if len(fixed) == 1:
                v = fixed.pop()
                text += f" -> {v} (repaired)"
                if info is not None:
                    info["repaired"] = raw
            elif plausible is not None and plausible(raw):
                # The comma often touches a neighbouring digit on the translucent HUD.  Do not let one
                # such mask decide anything by itself, but keep an exact table value as a vote: ``decided``
                # still requires agreement from a different mask family.  This recovers clear real chips
                # such as 12,675 where two local masks and the global mask read the same five digits.
                text += " (comma merged; exact signature candidate)"
            else:
                text, v = text + " (comma: glyphs split or merged)", None
        elif v is not None and conf < MIN_GLYPH_CONF:
            text, v = text + " (a glyph not sure)", None
        if v is not None:
            raw = v
            v = _table_repair(v, plausible)
            if v is None:
                text += " (not in signature table)"
            elif v != raw:
                text += f" -> {v} (table repair)"
                if info is not None:
                    info["repaired"] = raw
        if info is not None:
            info[name] = f"{text}({conf:.2f}{', taught' if taught else ''})"
        if v is not None:
            votes[v] = votes.get(v, 0) + (1.5 if taught else 1.0)
            family = name.rstrip("0123456789")
            families.setdefault(v, set()).add(family)
            # A table repair is a hypothesis, never a reason to stop before the independent system OCR.
            if votes[v] >= 3 and decided() == v and not (info or {}).get("repaired"):
                return v, votes
    value = decided()
    repaired = bool((info or {}).get("repaired"))
    if (value is None or repaired) and engine is not None and masks:
        from .ocr import parse_number
        m = masks[-1][1]
        masked = Image.fromarray(np.where(m[:, max(0, start - 4):], 0, 255).astype(np.uint8))
        if band is not None:
            by0, by1, bx1 = band
            original = Image.fromarray(big[max(0, by0):max(0, by1), max(0, start - 4):max(start, bx1)])
        else:
            original = Image.fromarray(big[:, max(0, start - 4):])
        engine_values = []
        printed = []
        engine_text = []
        for label, part in (("original", original), ("mask", masked)):
            if not part.width or not part.height:
                continue
            text = engine.read_text(part)
            engine_text.append(f"{label}={(text or '').strip()}")
            token = (text or "").strip()
            if re.fullmatch(r"[1-9][0-9]{0,2}(?:[, ][0-9]{3}){1,2}", token):
                printed.append(int(token.replace(",", "").replace(" ", "")))
            raw = parse_number(text)
            if raw is not None and (plausible is None or plausible(raw)):
                engine_values.append(raw)
        if info is not None:
            info["engine"] = "; ".join(engine_text)
        native_agreement = len(printed) == 2 and printed[0] == printed[1]
        glyph_agreement = (len(printed) == 1 and len(geometric_reads.get(printed[0], ())) >= 2
                           and len(geometric_reads) == 1 and not engine_values)
        if native_agreement or glyph_agreement:
            # A single grouped native reading of an unknown number needs corroboration
            # from complete, high-confidence glyph runs on two distinct mask families.
            if plausible is not None and not plausible(printed[0]) and raw_table_reads:
                if info is not None:
                    info["conflicting glyph reading"] = sorted(raw_table_reads)
                return None, votes
            if info is not None:
                info["printed agreement"] = printed[0]
                info.pop("repaired", None)
            return printed[0], votes
        exact = set(engine_values)
        if len(exact) == 1:
            engine_value = exact.pop()
            if repaired:
                # System OCR saw the untouched pixels, so it may restore a leading digit which the mask
                # lost (25,080 used to be silently changed to 2,000).  A table repair without this
                # independent confirmation is discarded below rather than shown as a false fact.
                value = engine_value
                if info is not None:
                    info["engine confirmed"] = engine_value
                    info.pop("repaired", None)
            else:
                votes[engine_value] = votes.get(engine_value, 0) + 1.0
                families.setdefault(engine_value, set()).add("engine")
                value = decided() or engine_value
                if info is not None and decided() is None:
                    info["engine exact"] = engine_value
    if repaired and (info or {}).get("repaired"):
        # The no-backend unit/portable path may still use the well-established crossed-7 / 0-8 repair on a
        # full-sized signature.  Tiny truncated readings (2,080 from the real 25,080 frame) are never repaired.
        return (value, votes) if engine is None and int((info or {})["repaired"]) >= 7000 else (None, votes)
    return value, votes


def find_chips(img: Image.Image, digits=None, icons: Optional[IconTemplates] = None,
               engine=None, robust: bool = True, plausible=None, *, retry: bool = True) -> List[Chip]:
    """All chips in the captured area, each with its icon and number (None if unsure).

    Boxes come from the colour blob (locate) and, with `robust`, from the chip's own text (anchor_boxes);
    the digits of every box are read by several binarizations that vote (read_digits).
    `robust=False` is the reader of 0.1.x, kept for the bench."""
    a = np.asarray(img.convert("RGB"))
    if not robust:
        return _find_chips_v1(a, digits, icons, engine)
    colour_boxes = locate(a)
    found: List[Tuple[Tuple[int, int, int, int], Optional[Anchor]]] = [(b, None) for b in colour_boxes]
    for an in anchors(a):
        found = [(c, x) for c, x in found if not _overlaps(an.box, c)] + [(an.box, an)]
    found.sort(key=lambda bx: bx[0][0])
    out: List[Chip] = []
    for (x0, y0, x1, y1), an in found:
        pad = max(1, (y1 - y0) // 8)
        cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
        crop = a[cy0:y1 + pad, cx0:x1 + pad]
        big = _enlarge(crop, CHIP_SCALE)
        _, imask, start = split_chip(big)
        if an is not None:
            start = max(0, (an.digits_x - cx0) * CHIP_SCALE - 2 * CHIP_SCALE)
        chip = Chip(box=(x0, y0, x1, y1))
        if icons is not None:
            tries = [imask]
            if an is not None:
                tries.insert(0, an.icon_mask)               # relative to the chip's own colour
                if an.icon_alt is not None:
                    tries.insert(1, an.icon_alt)            # against its own surroundings
            vm = violet_mask(big)
            vm[:, start:] = False
            tries.append(vm)
            for mask in tries:
                chip.icon, chip.icon_distance = icons.classify(mask)
                if chip.icon != "?":
                    break
            if chip.icon == "?" and an is not None:
                for mask in tries[:2]:
                    chip.icon, chip.icon_distance = icons.classify_margin(mask)
                    if chip.icon != "?":
                        chip.info["icon"] = f"by margin {chip.icon_distance:.2f}"
                        break
        if icons is not None and chip.icon == "?":
            chip.info["not read"] = "no known icon"        # not a chip of the row (HUD text, rock, debris)
            out.append(chip)
            continue
        band = None
        if an is not None:
            m = max(2, (an.row[3] - an.row[1]) // 3)
            rh = an.row[3] - an.row[1]
            x_stop = an.row[2] + max(1, int(round(0.15 * rh)))   # the digits' end (the box edge is further out)
            band = ((an.row[1] - m - cy0) * CHIP_SCALE, (an.row[3] + m - cy0) * CHIP_SCALE,
                    (x_stop - cx0) * CHIP_SCALE)
        chip.value, votes = read_digits(big, start, digits, engine, chip.info, band,
                                        an.polarity if an is not None else 1, plausible)
        # The content anchor survives bright/busy backgrounds, but on a normal lilac chip its tight digit
        # band can be damaged by a comma touching a glyph.  When the old colour-box finder saw the very same
        # chip, let that independent crop break a tie.  Its icon is already proven by this anchor; only a
        # fully decided number is borrowed.  Real 5120x1440 regression: 12,675 was crisp in the colour crop
        # while the tight anchor band cut it into unrelated fragments.
        if an is not None and (chip.value is None or "repaired" in chip.info):
            for colour in colour_boxes:
                if not _overlaps(an.box, colour):
                    continue
                lx0, ly0, lx1, ly1 = colour
                lpad = max(1, (ly1 - ly0) // 8)
                legacy = a[max(0, ly0 - lpad):ly1 + lpad, max(0, lx0 - lpad):lx1 + lpad]
                legacy_big = _enlarge(legacy, CHIP_SCALE)
                _, _, legacy_start = split_chip(legacy_big)
                legacy_info: Dict = {}
                legacy_value, legacy_votes = read_digits(
                    legacy_big, legacy_start, digits, engine, legacy_info, None, 1, plausible)
                if legacy_value is not None:
                    chip.value, votes = legacy_value, legacy_votes
                    chip.info["colour-box fallback"] = legacy_info
                    chip.info.pop("repaired", None)
                    break
        # The tight band can start after a leading digit on debris or compression artifacts.
        # The complete icon-to-edge plaque preserves that prefix. A conflicting grouped
        # number vetoes a short reading even when it happens to match the signature table.
        check_prefix = (chip.value is not None and chip.value < 10000 or
                        chip.value is None and votes and not chip.info.get("repaired"))
        if engine is not None and chip.icon == SIGNATURE_ICON and check_prefix:
            whole = (engine.read_text(Image.fromarray(big)) or "").strip()
            grouped = _grouped_number(whole)
            if grouped is None and getattr(engine, "name", "") == "windows":
                grouped = _windows_pin_number(img, chip.box, engine)
            if grouped is not None:
                if chip.value is not None and grouped != chip.value:
                    chip.info["whole plaque conflict"] = grouped
                    chip.value = None
                elif chip.value is None and grouped in votes and not chip.info.get("repaired"):
                    chip.value = grouped
                    chip.info["whole plaque confirmed"] = grouped
        if chip.value is None and votes:
            chip.info["unsure"] = [v for v, _ in sorted(votes.items(), key=lambda kv: -kv[1])[:3]]
        out.append(chip)
    # When a digit row survives but its pin does not, normalize that candidate's own
    # colour range and resample once. Never search the entire HUD a second time.
    if retry and icons is not None and engine is not None and out:
        pins = [c for c in out if c.icon == SIGNATURE_ICON]
        if any(c.value is not None for c in pins):
            return out
        # A known but unreadable pin takes precedence over every unknown mark.
        unknowns = sorted(pins or [c for c in out if c.icon == "?"],
                          key=lambda c: abs(c.box[0] + c.box[2] - img.width))
        for candidate in unknowns[:2]:
            x, y, right, bottom = candidate.box
            h = bottom - y
            if h > 96 or right - x > 720:
                continue
            left, top = max(0, x - h), max(0, y - h // 2)
            patch = a[top:bottom + h // 2, left:right + h]
            lo, hi = np.percentile(lum(patch), (4, 97))
            if hi - lo < 20:
                continue
            enhanced = np.clip((patch.astype(np.float32) - lo) * (230 / (hi - lo)) + 12, 0, 255)
            boosted = Image.fromarray(enhanced.astype(np.uint8))
            scale = 1.4
            boosted = boosted.resize((round(boosted.width * scale), round(boosted.height * scale)), Image.Resampling.LANCZOS)
            for other in find_chips(boosted, digits, icons, engine, plausible=plausible, retry=False):
                if other.icon != SIGNATURE_ICON or other.value is None or other.info.get("repaired"):
                    continue
                x0, y0, x1, y1 = other.box
                box = (left + round(x0 / scale), top + round(y0 / scale),
                       left + round(x1 / scale), top + round(y1 / scale))
                if not _overlaps(candidate.box, box):
                    continue
                # Verify on untouched RGB pixels at the recovered position. Resampling
                # alone can make an emission glyph or detached stroke look like a pin.
                original = img.crop(box)
                text = (engine.read_text(original.resize((original.width * 4, original.height * 4))) or "").strip()
                confirmed = _grouped_number(text)
                if confirmed is None and getattr(engine, "name", "") == "windows":
                    confirmed = _windows_pin_number(img, box, engine)
                if confirmed == other.value:
                    other.box = box
                    other.info["local contrast confirmed"] = True
                    out[out.index(candidate)] = other
                    break
    return out


def _find_chips_v1(a: np.ndarray, digits=None, icons: Optional[IconTemplates] = None, engine=None) -> List[Chip]:
    out: List[Chip] = []
    for (x0, y0, x1, y1) in locate(a):
        pad = max(1, (y1 - y0) // 8)
        crop = a[max(0, y0 - pad):y1 + pad, max(0, x0 - pad):x1 + pad]
        big = _enlarge(crop, CHIP_SCALE)
        dmask, imask, start = split_chip(big)
        chip = Chip(box=(x0, y0, x1, y1))
        if icons is not None:
            chip.icon, chip.icon_distance = icons.classify(imask)
        votes: Dict[int, float] = {}
        if digits is not None:
            v, conf, text = digits.read_mask(*segment_mask(dmask))
            taught = bool(getattr(digits, "last_taught", False))
            chip.info["digits"] = f"{text}({conf:.2f}{', taught' if taught else ''})"
            if v is not None:
                votes[v] = votes.get(v, 0) + (2.0 if taught else 1.0)
        if engine is not None:
            from .ocr import parse_number, variants
            part = Image.fromarray(big[:, max(0, start - 4):])
            for name, prepared in variants(part)[:2]:
                text = engine.read_text(prepared)
                v = parse_number(text)
                chip.info[name] = text.strip()
                if v is not None:
                    votes[v] = votes.get(v, 0) + 1.0
        if votes:
            ranked = sorted(votes.items(), key=lambda kv: -kv[1])
            top, score = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0.0
            if score >= 2 and score > second:
                chip.value = top
            else:
                chip.info["unsure"] = [v for v, s in ranked[:3]]
        out.append(chip)
    return out


class ChipReader:
    """Reader interface for the scanner loop: the number on the scan (pin) chip.

    Other chips (IR/EM/CS) are read too and kept in `last_chips` for display,
    but never taken as the scan signature. No pin chip -> None."""

    def __init__(self, digits, icons: Optional[IconTemplates], engine=None, robust: bool = True, plausible=None) -> None:
        self.digits = digits
        self.robust = robust
        self.icons = icons
        self.backend = engine
        self.plausible = plausible
        self.last_chips: List[Chip] = []
        self.last_text = ""
        self.last_info: Dict = {}

    @property
    def engine_name(self) -> str:
        return "chips: digits" + (f"+{self.backend.name}" if self.backend is not None else "")

    def read(self, img: Image.Image) -> Optional[int]:
        chips = find_chips(img, self.digits, self.icons, self.backend, self.robust, self.plausible)
        self.last_chips = chips
        self.last_text = " | ".join(f"{c.icon}:{c.value}{c.info}" for c in chips)
        pins = [c for c in chips if c.icon == SIGNATURE_ICON]
        if not pins:
            self.last_info = {"how": "no-scan-chip" if chips else "none", "value": None}
            return None
        w = img.width
        def distance(c):
            return (((c.box[0] + c.box[2] - w) / 2) ** 2 +
                    ((c.box[1] + c.box[3] - img.height) / 2) ** 2) ** .5
        pins.sort(key=distance)
        pin = pins[0]
        if (len(pins) > 1 and pins[1].value != pin.value and
                distance(pins[1]) - distance(pin) < (pin.box[3] - pin.box[1]) / 2):
            self.last_info = {"how": "ambiguous", "candidates": [c.value for c in pins[:2] if c.value]}
            return None
        printed = pin.info.get("printed agreement") or pin.info.get("colour-box fallback", {}).get("printed agreement")
        cluttered = any(chip.icon == "?" for chip in chips)
        # A number outside the finite table is useful as an honest "unknown signature" only when both
        # independent readers agree and the crop contains one clean, identified chip row.  On busy terrain
        # a second unidentified anchor is evidence that both readers may simply be transcribing unrelated
        # HUD text (the held-out 48,000 regression), so abstain instead of presenting a confident false pin.
        if (pin.value is not None and self.plausible is not None and not self.plausible(pin.value)
                and (printed != pin.value or cluttered)):
            pin.info["not in signature table"] = pin.value
            pin.value = None
        if pin.value is not None and pin.value < MIN_SIGNATURE:
            pin.info["not a signature"] = pin.value          # no group signature is below 1,000 (smallest 1,700)
            pin.value = None
        if pin.value is None:
            self.last_info = {"how": "ambiguous", "value": None, "candidates": pin.info.get("unsure", [])}
            return None
        self.last_info = {"how": "repaired" if "repaired" in pin.info else "chip", "value": pin.value, "pin_box": pin.box}
        return pin.value
