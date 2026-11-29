"""Reading the number out of a screenshot of the scanner readout.

Backends (all read a previously captured picture; none touches the game):
  windows   — built-in Windows OCR (Windows.Media.Ocr via the `winrt`/`winsdk`
              Python projections). Default on Windows.
  tesseract — Tesseract via `pytesseract` (needs tesseract.exe installed).
  macos     — Apple Vision; only used to test the chain on a Mac.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageFilter, ImageOps

# --------------------------------------------------------------------------
# Text -> number
# --------------------------------------------------------------------------

_CONFUSIONS = str.maketrans({
    "O": "0", "o": "0", "D": "0", "Q": "0",
    "I": "1", "l": "1", "|": "1", "!": "1", "i": "1",
    "S": "5", "s": "5", "B": "8", "Z": "2", "z": "2",
})
_SEP = " ,.\u00a0\u202f'\u2009"
_GROUPED = re.compile(r"\d{1,3}(?:[" + _SEP + r"]\d{3})+(?!\d)")
_PLAIN = re.compile(r"\d+")


def _fix_token(tok: str) -> str:
    """Map letter look-alikes to digits, but only inside mostly-numeric tokens."""
    digits = sum(ch.isdigit() for ch in tok)
    if digits and digits * 2 >= len(tok):
        return tok.translate(_CONFUSIONS)
    return tok


def parse_number(text: str, min_digits: int = 3, max_digits: int = 6) -> Optional[int]:
    """Best signature-looking integer in OCR text, or None.

    Handles thousands separators ("12,680", "12 680", "12.680"), OCR
    look-alikes ("1O755" -> 10755) and stray labels ("RS: 8570").
    The longest plausible number wins; ties go to the first one.
    """
    if not text:
        return None
    fixed = " ".join(_fix_token(t) for t in re.split(r"(\s+)", text) if not t.isspace())
    candidates: List[str] = []
    for m in _GROUPED.finditer(fixed):
        candidates.append(re.sub(r"\D", "", m.group(0)))
    rest = _GROUPED.sub(" ", fixed)
    candidates += _PLAIN.findall(rest)
    good = [c for c in candidates if min_digits <= len(c.lstrip("0") or "0") <= max_digits]
    if not good:
        return None
    best = max(good, key=len)
    return int(best)


# --------------------------------------------------------------------------
# Image preparation
# --------------------------------------------------------------------------

def _upscale(g: Image.Image, target_height: int, max_factor: int = 8) -> Image.Image:
    if g.height >= target_height:
        return g
    f = min(max_factor, max(2, -(-target_height // max(1, g.height))))  # ceil, at least x2
    return g.resize((g.width * f, g.height * f), Image.LANCZOS)


def _dark_on_light(g: Image.Image) -> Image.Image:
    """Light HUD text on a dark background -> dark text on light (what OCR engines expect)."""
    g = ImageOps.autocontrast(g, cutoff=1)
    hist = g.histogram()
    total = sum(hist) or 1
    mean = sum(i * n for i, n in enumerate(hist)) / total
    return ImageOps.invert(g) if mean < 128 else g


def _binarize(g: Image.Image) -> Image.Image:
    t = _otsu(g.histogram())
    return g.point(lambda p: 255 if p > t else 0)


def _pad(g: Image.Image) -> Image.Image:
    return ImageOps.expand(g, border=max(12, g.height // 3), fill=255)


def variants(img: Image.Image) -> List[Tuple[str, Image.Image]]:
    """Several renderings of the same crop. Engines disagree on thin glyphs
    (Windows OCR reads a bold '1' as '4'), so the reader votes across them."""
    g = img.convert("L")
    base = _dark_on_light(_upscale(g, 96))
    out = [
        ("bin", _pad(_binarize(base))),
        ("gray", _pad(base)),
        # thicker strokes: dark text on white grows with a min filter
        ("bin-bold", _pad(_binarize(base).filter(ImageFilter.MinFilter(3)))),
        ("bin-large", _pad(_binarize(_dark_on_light(_upscale(g, 160, max_factor=12))))),
        # thinner strokes, for fonts where digits run together
        ("bin-thin", _pad(_binarize(base).filter(ImageFilter.MaxFilter(3)))),
    ]
    return out


def _otsu(hist: List[int]) -> int:
    total = sum(hist)
    if not total:
        return 128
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


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------

class OcrUnavailable(RuntimeError):
    pass


class WindowsOcr:
    name = "windows"

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OcrUnavailable("Windows OCR exists only on Windows")
        try:
            from winrt.windows.media.ocr import OcrEngine  # type: ignore
            from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat  # type: ignore
            from winrt.windows.storage.streams import DataWriter  # type: ignore
            from winrt.windows.globalization import Language  # type: ignore
        except ImportError:
            try:
                from winsdk.windows.media.ocr import OcrEngine  # type: ignore
                from winsdk.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat  # type: ignore
                from winsdk.windows.storage.streams import DataWriter  # type: ignore
                from winsdk.windows.globalization import Language  # type: ignore
            except ImportError as e:  # pragma: no cover - Windows only
                raise OcrUnavailable("winrt packages are not installed (pip install -r requirements.txt)") from e
        self._SoftwareBitmap = SoftwareBitmap
        self._fmt = BitmapPixelFormat.BGRA8
        self._DataWriter = DataWriter
        engine = None
        try:
            engine = OcrEngine.try_create_from_language(Language("en-\x55\x53"))
        except Exception:
            engine = None
        if engine is None:
            engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise OcrUnavailable("Windows has no OCR language installed (Settings > Time & Language > Language)")
        self._engine = engine
        try:
            self._max_dim = int(OcrEngine.max_image_dimension)
        except Exception:
            self._max_dim = 2600
        import asyncio
        self._loop = asyncio.new_event_loop()

    def _bitmap(self, img: Image.Image):
        rgba = img.convert("RGBA")
        if max(rgba.size) > self._max_dim:
            rgba.thumbnail((self._max_dim, self._max_dim))
        data = rgba.tobytes("raw", "BGRA")
        writer = self._DataWriter()
        try:
            writer.write_bytes(data)
        except TypeError:
            writer.write_bytes(list(data))
        buf = writer.detach_buffer()
        return self._SoftwareBitmap.create_copy_from_buffer(buf, self._fmt, rgba.width, rgba.height)

    def read_text(self, img: Image.Image) -> str:
        bmp = self._bitmap(img)

        async def run():
            return await self._engine.recognize_async(bmp)

        result = self._loop.run_until_complete(run())
        return result.text or ""

    def read_words(self, img: Image.Image) -> List["OcrWord"]:
        """Every recognised word with its box (pixels of `img`)."""
        bmp = self._bitmap(img)
        sx = img.width / bmp.pixel_width if bmp.pixel_width else 1.0
        sy = img.height / bmp.pixel_height if bmp.pixel_height else 1.0

        async def run():
            return await self._engine.recognize_async(bmp)

        result = self._loop.run_until_complete(run())
        out: List[OcrWord] = []
        for li, line in enumerate(result.lines or []):
            for w in line.words or []:
                r = w.bounding_rect
                out.append(OcrWord(w.text or "", int(r.x * sx), int(r.y * sy),
                                   int((r.x + r.width) * sx), int((r.y + r.height) * sy), li))
        return out


class TesseractOcr:
    name = "tesseract"
    _WIN_PATHS = (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    )

    def __init__(self, cmd: Optional[str] = None) -> None:
        try:
            import pytesseract  # type: ignore
        except ImportError as e:
            raise OcrUnavailable("pytesseract is not installed") from e
        exe = cmd or shutil.which("tesseract")
        if not exe:
            # portable copy next to the program (README: "Tesseract рядом с программой"), then the usual installs
            from .config import app_dir
            local = [str(app_dir() / "tesseract" / ("tesseract.exe" if sys.platform == "win32" else "tesseract"))]
            exe = next((p for p in local + list(self._WIN_PATHS if sys.platform == "win32" else ()) if os.path.exists(p)), None)
        if not exe:
            raise OcrUnavailable("tesseract program not found")
        pytesseract.pytesseract.tesseract_cmd = exe
        self._pt = pytesseract

    def read_text(self, img: Image.Image) -> str:
        cfg = "--psm 7 -c tessedit_char_whitelist=0123456789,."
        return self._pt.image_to_string(img, config=cfg)

    def read_number_text(self, img: Image.Image) -> str:
        """One HUD value: digits, separators and %."""
        return self._pt.image_to_string(img, config="--psm 7 -c tessedit_char_whitelist=0123456789.,%")

    def read_words(self, img: Image.Image) -> List["OcrWord"]:
        d = self._pt.image_to_data(img, config="--psm 11", output_type=self._pt.Output.DICT)
        out: List[OcrWord] = []
        for i, t in enumerate(d.get("text", [])):
            if t and t.strip():
                x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
                out.append(OcrWord(t.strip(), x, y, x + w, y + h, int(d.get("line_num", [0] * (i + 1))[i])))
        return out


class MacVisionOcr:
    name = "macos"

    def __init__(self) -> None:
        if sys.platform != "darwin":
            raise OcrUnavailable("Apple Vision exists only on macOS")
        try:
            import Vision  # type: ignore
            from Foundation import NSData  # type: ignore
        except ImportError as e:
            raise OcrUnavailable("pyobjc-framework-Vision is not installed") from e
        self._Vision = Vision
        self._NSData = NSData

    def read_text(self, img: Image.Image) -> str:
        import io
        V = self._Vision
        bio = io.BytesIO()
        img.convert("RGB").save(bio, format="PNG")
        data = self._NSData.dataWithBytes_length_(bio.getvalue(), len(bio.getvalue()))
        req = V.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(V.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        handler = V.VNImageRequestHandler.alloc().initWithData_options_(data, None)
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            return ""
        out = []
        for obs in req.results() or []:
            top = obs.topCandidates_(1)
            if top:
                out.append(str(top[0].string()))
        return " ".join(out)

    def read_words(self, img: Image.Image) -> List["OcrWord"]:
        """Vision returns phrases; each is split into words with boxes shared out by length."""
        import io
        V = self._Vision
        bio = io.BytesIO()
        img.convert("RGB").save(bio, format="PNG")
        data = self._NSData.dataWithBytes_length_(bio.getvalue(), len(bio.getvalue()))
        req = V.VNRecognizeTextRequest.alloc().init()
        req.setRecognitionLevel_(V.VNRequestTextRecognitionLevelAccurate)
        req.setUsesLanguageCorrection_(False)
        handler = V.VNImageRequestHandler.alloc().initWithData_options_(data, None)
        ok, err = handler.performRequests_error_([req], None)
        if not ok:
            return []
        W, H = img.size
        out: List[OcrWord] = []
        for li, obs in enumerate(req.results() or []):
            top = obs.topCandidates_(1)
            if not top:
                continue
            text = str(top[0].string())
            bb = obs.boundingBox()
            x0, x1 = bb.origin.x * W, (bb.origin.x + bb.size.width) * W
            y0, y1 = (1 - bb.origin.y - bb.size.height) * H, (1 - bb.origin.y) * H
            out += split_phrase(text, x0, y0, x1, y1, li)
        return out


@dataclass
class OcrWord:
    """One recognised word and its box (x1/y1 exclusive) in the picture given to the engine."""
    text: str
    x0: int
    y0: int
    x1: int
    y1: int
    line: int = 0          # engine's own line number (words of one line share it)

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def h(self) -> int:
        return self.y1 - self.y0


def split_phrase(text: str, x0: float, y0: float, x1: float, y1: float, line: int = 0) -> List[OcrWord]:
    """Engines that box whole phrases: give each word a share of the width by its length."""
    words = text.split()
    if not words:
        return []
    total = len(text) or 1
    out, pos = [], 0
    for w in words:
        i = text.index(w, pos)
        a = x0 + (x1 - x0) * i / total
        b = x0 + (x1 - x0) * (i + len(w)) / total
        out.append(OcrWord(w, int(a), int(y0), int(round(b)), int(round(y1)), line))
        pos = i + len(w)
    return out


def read_words_scaled(engine, img: Image.Image, scale: int = 3) -> List[OcrWord]:
    """Enlarge small HUD text before recognition; boxes come back in `img` pixels."""
    big = img.convert("RGB")
    if scale > 1:
        big = big.resize((big.width * scale, big.height * scale), Image.LANCZOS)
    words = engine.read_words(big)
    for w in words:
        w.x0, w.y0, w.x1, w.y1 = w.x0 // scale, w.y0 // scale, -(-w.x1 // scale), -(-w.y1 // scale)
    return words


def text_bands(img: Image.Image, min_h: int = 5, max_h: int = 40) -> List[Tuple[int, int]]:
    """Rows of bright HUD text (y0, y1) found by a horizontal projection of bright pixels."""
    import numpy as np
    a = np.asarray(img.convert("RGB")).astype(int)
    bright = a.max(axis=2) > 165
    prof = bright.sum(axis=1)
    on = prof >= max(2, int(0.01 * a.shape[1]))
    bands, start, gap = [], None, 0
    for y, f in enumerate(on.tolist() + [False, False, False]):
        if f:
            if start is None:
                start = y
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 1:
                y1 = y - gap + 1
                if y1 - start >= min_h:
                    bands.append((start, y1))
                start, gap = None, 0
    out = []
    for y0, y1 in bands:                      # tall bands are two touching rows: split them
        if y1 - y0 > max_h:
            sub = prof[y0:y1]
            cut = y0 + int(np.argmin(sub[len(sub) // 4: 3 * len(sub) // 4])) + len(sub) // 4
            out += [(y0, cut), (cut, y1)]
        else:
            out.append((y0, y1))
    return out


def make_backend(name: str = "auto", tesseract_cmd: Optional[str] = None):
    """Return a backend; 'auto' = windows -> macos -> tesseract."""
    order = {
        "auto": ["windows", "macos", "tesseract"],
        "windows": ["windows", "tesseract"],  # Windows OCR first, Tesseract as fallback
        "tesseract": ["tesseract"],
        "macos": ["macos"],
    }.get(name, ["windows", "macos", "tesseract"])
    errors = []
    for n in order:
        try:
            if n == "windows":
                return WindowsOcr()
            if n == "macos":
                return MacVisionOcr()
            if n == "tesseract":
                return TesseractOcr(tesseract_cmd)
        except OcrUnavailable as e:
            errors.append(f"{n}: {e}")
    raise OcrUnavailable("no OCR available — " + "; ".join(errors))


# Digits OCR engines confuse with each other (observed: Windows OCR '1' -> '4').
CONFUSABLE: Dict[str, str] = {
    "1": "47", "4": "1", "7": "1", "0": "86", "8": "0369", "3": "8", "5": "6", "6": "58", "9": "8",
}


def repairs(value: int) -> List[int]:
    """All numbers that differ from `value` by one commonly confused digit."""
    s = str(value)
    out = []
    for i, ch in enumerate(s):
        for alt in CONFUSABLE.get(ch, ""):
            if i == 0 and alt == "0":
                continue
            out.append(int(s[:i] + alt + s[i + 1:]))
    return out


class Reader:
    """Screenshot -> whole number (digits only), or None when unsure.

    Sources: the built-in digit reader (segmentation + nearest neighbours, can be
    taught the real HUD font) and the OCR engine on several preprocessing
    variants. Every source votes; only *plausible* numbers count (an exact
    multiple of a table signature within the configured global count cap). A plausible number is accepted
    when it has at least two votes and strictly more than any other
    plausible number. A tie is reported as ambiguous ("check"), not guessed.
    If nothing is plausible, one commonly confused digit may be corrected
    when that gives exactly one plausible number (flagged as "repaired").
    `last_info["how"]`: vote | repaired | ambiguous | weak | implausible | none | secondary.
    """

    def __init__(self, backend, plausible: Optional[Callable[[int], bool]] = None,
                 secondary=None, max_variants: int = 5, digits=None) -> None:
        self.backend = backend
        self.plausible = plausible
        self.secondary = secondary
        self.digits = digits
        self.max_variants = max_variants
        self.last_text = ""
        self.last_info: Dict[str, object] = {}

    @property
    def engine_name(self) -> str:
        names = (["digits"] if self.digits is not None else []) + ([self.backend.name] if self.backend else []) \
            + ([self.secondary.name] if self.secondary else [])
        return "+".join(names) or "none"

    def _is_plausible(self, v: Optional[int]) -> bool:
        return v is not None and (self.plausible is None or self.plausible(v))

    def read(self, img: Image.Image) -> Optional[int]:
        votes: Dict[int, float] = {}
        parts: List[str] = []
        order: List[int] = []

        def vote(v: Optional[int], weight: float) -> None:
            if v is None or weight <= 0:
                return
            votes[v] = votes.get(v, 0.0) + weight
            if v not in order:
                order.append(v)

        dv = None
        if self.digits is not None:
            dv, conf, dtext = self.digits.read_value(img)
            taught = bool(getattr(self.digits, "last_taught", False))
            parts.append(f"digits:{dtext!r}({conf:.2f}{', taught' if taught else ''})")
            # A reading made of glyphs the owner taught counts as two votes; an untaught
            # one (unseen font: can be confidently wrong) needs the OCR engine to agree.
            vote(dv, 2.0 if taught else (1.0 if conf >= 0.15 else 0.0))
        if self.backend is not None:
            for i, (name, prepared) in enumerate(variants(img)[: self.max_variants]):
                text = self.backend.read_text(prepared)
                v = parse_number(text)
                parts.append(f"{name}:{text.strip()!r}")
                vote(v, 1.0)
                # early exit: two independent sources already agree on a plausible number
                if self._is_plausible(v) and votes.get(v, 0) >= 3 and v == dv:
                    break
                if i == 1 and dv is None and self._is_plausible(v) and votes.get(v, 0) >= 2:
                    break
        self.last_text = " | ".join(parts)

        good = sorted((v for v in votes if self._is_plausible(v)), key=lambda v: (-votes[v], order.index(v)))
        if good:
            top = good[0]
            second = votes[good[1]] if len(good) > 1 else 0.0
            if votes[top] >= 2 and votes[top] > second:
                return self._done("vote", votes, top)
            if len(good) > 1 and votes[top] == second:
                self.last_info = {"how": "ambiguous", "votes": votes, "value": None,
                                  "candidates": [v for v in good if votes[v] == votes[top]]}
                return None
            if self.secondary is None:
                self.last_info = {"how": "weak", "votes": votes, "value": None, "candidates": good[:3]}
                return None
        elif self.plausible is not None and votes:
            fixed = {r for v in votes for r in repairs(v) if self.plausible(r)}
            if len(fixed) == 1:
                return self._done("repaired", votes, fixed.pop())
        if self.secondary is not None:
            for name, prepared in variants(img)[:2]:
                text = self.secondary.read_text(prepared)
                v = parse_number(text)
                self.last_text += f" | {self.secondary.name}-{name}:{text.strip()!r}"
                vote(v, 1.0)
            good = sorted((v for v in votes if self._is_plausible(v)), key=lambda v: -votes[v])
            if good and votes[good[0]] >= 2 and (len(good) == 1 or votes[good[0]] > votes[good[1]]):
                return self._done("secondary", votes, good[0])
        if self.plausible is None and votes:  # no table: plain majority
            return self._done("vote", votes, max(order, key=lambda v: votes[v]))
        self.last_info = {"how": "implausible" if votes else "none", "votes": votes, "value": None}
        return None

    def _done(self, how: str, votes, value: int) -> int:
        self.last_info = {"how": how, "votes": votes, "value": value}
        return value


def make_reader(name: str = "auto", tesseract_cmd: Optional[str] = None,
                plausible: Optional[Callable[[int], bool]] = None, mode: str = "plain"):
    """mode "chips": find the scan chip above the crosshair; "plain": the whole area is one number."""
    if mode == "chips":
        from .chips import ChipReader, IconTemplates, default_icon_path
        from .digits import DigitModel, DigitReader, default_paths
        digits = DigitReader(DigitModel.load(default_paths()))
        try:
            engine = make_backend(name, tesseract_cmd)
        except OcrUnavailable:
            engine = None
        return ChipReader(digits, IconTemplates.load(default_icon_path()), engine, plausible=plausible)
    digits = None
    try:
        from .digits import DigitModel, DigitReader, default_paths
        digits = DigitReader(DigitModel.load(default_paths()))
    except Exception:
        digits = None  # model missing or numpy absent: the OCR engine alone
    try:
        primary = make_backend(name, tesseract_cmd)
    except OcrUnavailable:
        if digits is None:
            raise
        primary = None
    secondary = None
    if primary is not None and primary.name != "tesseract":
        try:
            secondary = TesseractOcr(tesseract_cmd)
        except OcrUnavailable:
            secondary = None
    return Reader(primary, plausible=plausible, secondary=secondary, digits=digits)


def plausibility(table, max_count: int = 10) -> Callable[[int], bool]:
    """True when `value` is an exact multiple (1..max_count) of any table signature."""
    # 0.6.0: a group is one-object signature × N, the same 1..max_count as the matcher.
    allowed = {e.base * k for e in table for k in range(1, max_count + 1)}
    return allowed.__contains__
