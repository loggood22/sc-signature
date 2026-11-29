import pytest

from sc_signature.ocr import parse_number
from sc_signature.scanner import Stabilizer


@pytest.mark.parametrize("text,value", [
    ("10755", 10755),
    ("12,680", 12680),
    ("RS: 8 570", 8570),
    ("12.680", 12680),
    ("1O755", 10755),
    ("RS 3l70", 3170),
    ("  21510\n", 21510),
    ("12 680", 12680),
])
def test_parse(text, value):
    assert parse_number(text) == value


@pytest.mark.parametrize("text", ["", "RS", "abc", "12"])
def test_parse_none(text):
    assert parse_number(text) is None


def test_stabilizer():
    s = Stabilizer(2)
    assert not s.pending
    assert s.feed(10755) is None
    assert s.pending
    assert s.feed(10755) == 10755
    assert not s.pending
    assert s.feed(10755) is None       # same value is not re-announced
    assert not s.pending
    assert s.feed(None) is None
    assert s.feed(8570) is None
    assert s.pending
    assert s.feed(8571) is None        # flicker resets the count
    assert s.pending
    assert s.feed(8571) == 8571
    assert not s.pending


def test_unchanged_frame_is_still_read_while_candidate_needs_confirmation():
    """Regression: a perfectly static HUD must not wait for an unrelated screen change."""
    s = Stabilizer(2)
    digest = "same pixels"
    last_digest = None

    should_read = digest != last_digest or s.pending
    assert should_read
    last_digest = digest
    assert s.feed(10755) is None

    should_read = digest != last_digest or s.pending
    assert should_read
    assert s.feed(10755) == 10755

    # Once confirmed, identical frames are skipped again so OCR does not spin forever.
    assert not (digest != last_digest or s.pending)


def test_stabilizer_tolerates_one_background_distorted_frame_but_not_two():
    s = Stabilizer(2)
    assert s.feed(11700) is None
    assert s.feed(None) is None and s.pending
    assert s.feed(11700) == 11700

    s = Stabilizer(2)
    assert s.feed(7200) is None
    assert s.feed(None) is None and s.pending
    assert s.feed(None) is None and not s.pending
    assert s.feed(7200) is None
