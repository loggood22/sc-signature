"""Own digit reader: segment the crop into glyphs, classify each by nearest neighbours.

The scanner shows only digits (and maybe a thousands separator) in one HUD
font, so a small classifier beats a general OCR engine on odd "square" fonts.
The shipped model (digits_model.npz) is trained on OFL fonts only
(tools/train_digits.py). Real HUD glyphs taught by the owner
(tools/teach_digits.py -> digits_user.npz next to the program) are added on
top and count more.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image, ImageOps

SIDE = 16                     # glyph is normalised into SIDE x SIDE
ASPECT_WEIGHT = 6             # how many feature slots carry the width/height ratio
TARGET_HEIGHT = 96            # crop is enlarged to about this height before segmenting
USER_WEIGHT = 3.0             # votes of owner-taught samples count this much more
TAUGHT_DISTANCE = 0.7         # a glyph this close to a taught one counts as "known font"


def _otsu(hist) -> int:
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    w_b = 0
    sum_b = 0.0
    best_t, best_var = 128, -1.0
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best_var:
            best_var, best_t = var, t
    return best_t


def ink_mask(img: Image.Image) -> np.ndarray:
    """Boolean array, True = glyph ink (the HUD text), after enlarging and Otsu."""
    g = img.convert("L")
    if g.height < TARGET_HEIGHT:
        f = min(8, max(2, -(-TARGET_HEIGHT // max(1, g.height))))
        g = g.resize((g.width * f, g.height * f), Image.LANCZOS)
    g = ImageOps.autocontrast(g, cutoff=1)
    a = np.asarray(g, dtype=np.uint8)
    if a.mean() < 128:          # light text on dark: ink is the bright part
        a = 255 - a
    t = _otsu(np.bincount(a.ravel(), minlength=256).tolist())
    return a <= t


def _components(mask: np.ndarray) -> List[Tuple[int, int, int, int, int]]:
    """Connected components (8-neighbour): list of (x0, y0, x1, y1, area), x1/y1 exclusive.

    Labelled by runs (one horizontal run of set pixels is one node; runs of neighbouring rows that touch,
    diagonals included, are joined), so the cost grows with the number of runs, not of pixels."""
    m = np.asarray(mask, dtype=bool)
    h, w = m.shape
    if h == 0 or w == 0 or not m.any():
        return []
    padded = np.zeros((h, w + 2), dtype=np.int8)
    padded[:, 1:-1] = m
    d = np.diff(padded, axis=1)
    ys_s, xs_s = np.nonzero(d == 1)          # run starts (x), per row, in order
    ys_e, xs_e = np.nonzero(d == -1)         # run ends (exclusive)
    n = len(xs_s)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    rows_y = ys_s.tolist()
    starts = xs_s.tolist()
    ends = xs_e.tolist()
    # index range of runs per row
    first = {}
    for i, y in enumerate(rows_y):
        first.setdefault(y, [i, i])[1] = i + 1
    for y, (a, b) in first.items():
        prev = first.get(y - 1)
        if not prev:
            continue
        j, jend = prev
        for i in range(a, b):
            s0, e0 = starts[i], ends[i]
            while j < jend and ends[j] < s0:          # previous-row run entirely left (no diagonal touch)
                j += 1
            k = j
            while k < jend and starts[k] <= e0:       # touches (8-neighbour: e >= s and s <= e)
                ri, rk = find(i), find(k)
                if ri != rk:
                    parent[ri] = rk
                k += 1
    boxes = {}
    for i in range(n):
        r = find(i)
        y, s0, e0 = rows_y[i], starts[i], ends[i]
        b = boxes.get(r)
        if b is None:
            boxes[r] = [s0, y, e0, y + 1, e0 - s0, i]
        else:
            if s0 < b[0]: b[0] = s0
            if e0 > b[2]: b[2] = e0
            if y + 1 > b[3]: b[3] = y + 1
            b[4] += e0 - s0
    # same order as a row-major scan finds the components: by the first run (top-most, then left-most)
    return [(b[0], b[1], b[2], b[3], b[4]) for b in sorted(boxes.values(), key=lambda b: b[5])]


def segment(img: Image.Image) -> Tuple[np.ndarray, List[Tuple[int, int, int, int]]]:
    """Return (mask, digit boxes left to right). Separators and specks are dropped."""
    return segment_mask(ink_mask(img))


def segment_mask(mask: np.ndarray) -> Tuple[np.ndarray, List[Tuple[int, int, int, int]]]:
    comps = _components(mask)
    if not comps:
        return mask, []
    hmax = max(c[3] - c[1] for c in comps if c[4] >= 6) if any(c[4] >= 6 for c in comps) else 0
    if hmax < 8:
        return mask, []
    tall = [c for c in comps if (c[3] - c[1]) >= 0.55 * hmax and c[4] >= 0.02 * hmax * hmax]
    tall.sort(key=lambda c: c[0])
    merged: List[List[int]] = []
    for x0, y0, x1, y1, _ in tall:   # broken strokes: merge boxes that overlap horizontally
        if merged:
            m = merged[-1]
            overlap = min(m[2], x1) - max(m[0], x0)
            if overlap > 0.5 * min(m[2] - m[0], x1 - x0):
                m[0], m[1], m[2], m[3] = min(m[0], x0), min(m[1], y0), max(m[2], x1), max(m[3], y1)
                continue
        merged.append([x0, y0, x1, y1])
    merged = _split_wide(mask, merged, hmax)
    # Small pieces inside a digit's column (e.g. a detached dot or bar) join that digit
    for x0, y0, x1, y1, a in comps:
        if (y1 - y0) >= 0.55 * hmax or a < 0.01 * hmax * hmax:
            continue
        cx = (x0 + x1) / 2
        for m in merged:
            if m[0] <= cx < m[2] and y0 >= m[1] - 2 and y1 <= m[3] + 2:
                m[0], m[1], m[2], m[3] = min(m[0], x0), min(m[1], y0), max(m[2], x1), max(m[3], y1)
                break
    return mask, [tuple(m) for m in merged]


def _split_wide(mask: np.ndarray, boxes: List[List[int]], hmax: int) -> List[List[int]]:
    """Touching digits form one wide component: cut it at the emptiest columns."""
    if not boxes:
        return boxes
    # the width of ONE digit: from the boxes that are one ordinary digit (not a narrow "1", not a merged
    # pair); none of those (e.g. "2" + "000" in one piece... or only "1"s) -> a typical digit's width
    singles = sorted(b[2] - b[0] for b in boxes if 0.45 * hmax <= (b[2] - b[0]) <= 1.05 * hmax)
    ref = singles[len(singles) // 2] if singles else 0.66 * hmax
    ref = max(ref, 0.55 * hmax)
    out: List[List[int]] = []
    for b in boxes:
        w = b[2] - b[0]
        if w < 1.6 * ref or int(round(w / ref)) < 2:
            out.append(b)
            continue
        cols = mask[b[1]:b[3], b[0]:b[2]].sum(axis=0)

        def cuts_for(n):
            cuts = []
            for k in range(1, n):
                centre = int(k * w / n)
                half = max(1, int(w / n * 0.35))
                lo, hi = max(1, centre - half), min(w - 1, centre + half)
                if hi > lo:
                    cuts.append(lo + int(np.argmin(cols[lo:hi])))
            return cuts
        # how many digits are in the piece: by the font's digit width (about 0.8 of the height: "0" is wider
        # than "2", so the width of a neighbour misleads); one more or one less only when its cuts go
        # through clearly emptier columns
        def option(n):
            cuts = cuts_for(n)
            edges = [0] + cuts + [w]
            widths = [z - a for a, z in zip(edges, edges[1:])]
            if n < 2 or len(cuts) != n - 1 or min(widths) < 0.4 * hmax:
                return None
            return (max(int(cols[c]) for c in cuts), n, cuts)
        n0 = max(2, int(round(w / (0.8 * hmax))))
        best = option(n0)
        for n in (n0 - 1, n0 + 1):
            o = option(n)
            if o is not None and (best is None or o[0] < 0.5 * best[0]):
                best = o
        if best is None:
            out.append(b)
            continue
        cuts = best[2]
        edges = [0] + cuts + [w]
        for a, z in zip(edges, edges[1:]):
            if z - a >= 2:
                sub = mask[b[1]:b[3], b[0] + a:b[0] + z]
                rows = np.nonzero(sub.any(axis=1))[0]
                if len(rows):
                    out.append([b[0] + a, b[1] + int(rows[0]), b[0] + z, b[1] + int(rows[-1]) + 1])
    return out


def features(mask: np.ndarray, box) -> np.ndarray:
    x0, y0, x1, y1 = box
    glyph = mask[y0:y1, x0:x1]
    h, w = glyph.shape
    scale = SIDE / max(h, 1)
    nw = max(1, min(SIDE, int(round(w * scale))))
    im = Image.fromarray((glyph * 255).astype(np.uint8)).resize((nw, SIDE), Image.BILINEAR)
    canvas = np.zeros((SIDE, SIDE), dtype=np.float32)
    off = (SIDE - nw) // 2
    canvas[:, off:off + nw] = np.asarray(im, dtype=np.float32) / 255.0
    v = canvas.ravel()
    n = np.linalg.norm(v)
    v = v / n if n > 0 else v
    aspect = np.full(ASPECT_WEIGHT, min(w / max(h, 1), 1.5) * 0.25, dtype=np.float32)
    return np.concatenate([v, aspect])


class DigitModel:
    def __init__(self, X: np.ndarray, y: np.ndarray, w: Optional[np.ndarray] = None) -> None:
        self.X = X.astype(np.float32)
        self.y = y.astype(np.int64)
        self.w = np.ones(len(y), dtype=np.float32) if w is None else w.astype(np.float32)
        self.last_nearest_taught = False
        self._user = self.w > 1.0
        self._xsq = np.einsum("ij,ij->i", self.X, self.X)      # |x|^2 once: distances by one matrix product

    @classmethod
    def load(cls, paths: List[Path]) -> "DigitModel":
        Xs, ys, ws = [], [], []
        for i, p in enumerate(paths):
            if p and Path(p).exists():
                d = np.load(p)
                Xs.append(d["X"].astype(np.float32))
                ys.append(d["y"])
                ws.append(np.full(len(d["y"]), 1.0 if i == 0 else USER_WEIGHT, dtype=np.float32))
        if not Xs:
            raise FileNotFoundError("no digit model")
        return cls(np.concatenate(Xs), np.concatenate(ys), np.concatenate(ws))

    def classify(self, f: np.ndarray, k: int = 7) -> Tuple[int, float, float]:
        """(digit, confidence 0..1, nearest distance). Sets self.last_nearest_taught."""
        f = np.asarray(f, dtype=np.float32)
        d = np.sqrt(np.maximum(self._xsq + float(f @ f) - 2.0 * (self.X @ f), 0.0))
        idx = np.argpartition(d, min(k, len(d) - 1))[:k]
        scores = np.zeros(10, dtype=np.float32)
        for i in idx:
            scores[self.y[i]] += self.w[i] / (d[i] + 1e-3)
        order = np.argsort(scores)[::-1]
        best, second = scores[order[0]], scores[order[1]]
        conf = float((best - second) / (best + 1e-9))
        # Taught = the closest of the owner's real HUD glyphs is close and agrees with the answer.
        self.last_nearest_taught = False
        if self._user.any():
            du = np.where(self._user, d, np.inf)
            j = int(np.argmin(du))
            self.last_nearest_taught = bool(du[j] < TAUGHT_DISTANCE and self.y[j] == order[0])
        return int(order[0]), conf, float(d[idx].min())


class DigitReader:
    """Engine-like object: read_value(img) -> (value or None, confidence, text)."""
    name = "digits"

    def __init__(self, model: DigitModel, max_distance: float = 0.9, min_conf: float = 0.35) -> None:
        self.model = model
        self.max_distance = max_distance
        self.min_conf = min_conf
        # True when every digit of the last reading matched a glyph the owner taught.
        # Untaught readings of an unseen font can be confidently wrong, so the
        # caller does not trust them alone.
        self.last_taught = False

    def read_value(self, img: Image.Image) -> Tuple[Optional[int], float, str]:
        """Whole numbers only: glyphs that do not look like a digit (letters, separators
        that survived as tall shapes) break the run; the longest run of 3..6 digits wins."""
        return self.read_mask(*segment(img))

    def read_mask(self, mask: np.ndarray, boxes) -> Tuple[Optional[int], float, str]:
        self.last_taught = False
        if not boxes:
            return None, 0.0, "no glyphs"
        runs, cur = [], []
        for b in boxes:
            dg, conf, dist = self.model.classify(features(mask, b))
            if dist > self.max_distance:
                if cur:
                    runs.append(cur)
                cur = []
                continue
            cur.append((dg, conf, self.model.last_nearest_taught))
        if cur:
            runs.append(cur)
        runs = [r for r in runs if 3 <= len(r) <= 6 and r[0][0] != 0]
        if not runs:
            return None, 0.0, f"{len(boxes)} glyphs, no digit run"
        best = max(runs, key=len)
        text = "".join(str(d) for d, _, _ in best)
        self.last_taught = all(t for _, _, t in best)
        return int(text), float(min(c for _, c, _ in best)), text

    def read_text(self, img: Image.Image) -> str:  # engine interface, for probes
        v, c, t = self.read_value(img)
        return t


def default_paths() -> List[Path]:
    """[shipped OFL model, glyphs from real game screenshots (shipped), owner-taught glyphs]."""
    from .config import app_dir, bundled_dir

    def shipped(name: str) -> Path:
        p = bundled_dir() / "sc_signature" / name
        return p if p.exists() else Path(__file__).resolve().parent / name
    return [shipped("digits_model.npz"), shipped("digits_game.npz"), app_dir() / "digits_user.npz"]
