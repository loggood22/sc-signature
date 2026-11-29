"""Voting, plausibility and digit repair, with a fake engine that makes Windows-OCR-like mistakes."""
from pathlib import Path

from PIL import Image

from sc_signature.matcher import load_table
from sc_signature.ocr import Reader, plausibility, repairs, variants

TABLE = load_table(Path(__file__).resolve().parent.parent / "shared" / "signatures.csv")
PLAUSIBLE = plausibility(TABLE)
IMG = Image.new("RGB", (120, 30), (0, 0, 0))


class Scripted:
    """Returns the scripted texts in turn, one per OCR call."""
    name = "fake"

    def __init__(self, *texts):
        self.texts = list(texts)
        self.calls = 0

    def read_text(self, img):
        t = self.texts[min(self.calls, len(self.texts) - 1)]
        self.calls += 1
        return t


def test_variants_are_distinct_and_dark_on_light():
    vs = variants(IMG)
    assert len(vs) >= 4
    for name, v in vs:
        assert v.mode == "L" and v.height > IMG.height  # enlarged, grey/b&w


def test_plausibility():
    assert PLAUSIBLE(14340) and PLAUSIBLE(3170) and PLAUSIBLE(8000) and PLAUSIBLE(25800)
    assert PLAUSIBLE(12680)  # Quantainium x4: every signature x 1..max_count is valid
    assert not PLAUSIBLE(44340) and not PLAUSIBLE(12345)


def test_plausible_variant_outvotes_misread():
    r = Reader(Scripted("44,340", "14,340", "44,340", "14340", "44340"), plausible=PLAUSIBLE)
    assert r.read(IMG) == 14340 and r.last_info["how"] == "vote"


def test_one_to_four_is_repaired():
    assert 14340 in repairs(44340)
    r = Reader(Scripted("44,340"), plausible=PLAUSIBLE)
    assert r.read(IMG) == 14340 and r.last_info["how"] == "repaired"


def test_repair_only_when_unambiguous():
    # no single confused digit turns 12345 into a table multiple -> it stays as read
    r = Reader(Scripted("12345"), plausible=PLAUSIBLE)
    assert r.read(IMG) is None and r.last_info["how"] == "implausible"


def test_tie_between_plausible_numbers_is_not_guessed():
    # the real Windows case: bin/bin-bold read 10155, gray/bin-large read 10755 (both plausible)
    r = Reader(Scripted("10155", "10755", "10155", "10755", ""), plausible=PLAUSIBLE)
    assert r.read(IMG) is None
    assert r.last_info["how"] == "ambiguous" and set(r.last_info["candidates"]) == {10155, 10755}


def test_single_vote_is_too_weak():
    r = Reader(Scripted("10755", "", "", "", ""), plausible=PLAUSIBLE)
    assert r.read(IMG) is None and r.last_info["how"] == "weak"


class FakeDigits:
    def __init__(self, value, conf, taught=False):
        self.value, self.conf, self.last_taught = value, conf, taught

    def read_value(self, img):
        return self.value, self.conf, str(self.value)


def test_confident_digit_reader_breaks_the_tie():
    r = Reader(Scripted("10155", "10755", "10155", "10755", ""), plausible=PLAUSIBLE, digits=FakeDigits(10755, 0.8))
    assert r.read(IMG) == 10755 and r.last_info["how"] == "vote"


def test_digit_reader_alone_when_engine_reads_garbage():
    # Orbitron-like: Windows OCR returns letters; a confident (taught) digit reader is enough
    r = Reader(Scripted("azzz", "eeee", "", "søøø", ""), plausible=PLAUSIBLE, digits=FakeDigits(6000, 0.9, taught=True))
    assert r.read(IMG) == 6000


def test_untaught_digit_reader_alone_is_not_enough():
    # the real failure: untaught reader said 8500 (plausible) for Orbitron 8570 with confidence 0.51
    r = Reader(Scripted("as-E", "esnz", "es-ø", "as-a", "as-E"), plausible=PLAUSIBLE, digits=FakeDigits(8500, 0.51))
    assert r.read(IMG) is None and r.last_info["how"] == "weak"


def test_early_exit_when_two_agree():
    eng = Scripted("10755", "10755", "99999")
    r = Reader(eng, plausible=PLAUSIBLE)
    assert r.read(IMG) == 10755 and eng.calls == 2


def test_secondary_engine_as_last_resort():
    sec = Scripted("6340")
    sec.name = "tesseract"
    r = Reader(Scripted("ABC"), plausible=PLAUSIBLE, secondary=sec)
    assert r.read(IMG) == 6340 and r.last_info["how"] == "secondary"


def test_without_plausibility_majority_wins():
    r = Reader(Scripted("111", "222", "222", "333", "222"))
    assert r.read(IMG) == 222
