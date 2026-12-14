import numpy as np
import pytest
from gametool.vision.glyph import GlyphNumberReader, UnknownGlyph

ZERO = np.array(
    [
        [0, 255, 255, 255, 0],
        [255, 0, 0, 0, 255],
        [255, 0, 0, 0, 255],
        [255, 0, 0, 0, 255],
        [0, 255, 255, 255, 0],
    ],
    dtype=np.uint8,
)
ONE = np.array(
    [
        [0, 255, 0],
        [255, 255, 0],
        [0, 255, 0],
        [0, 255, 0],
        [255, 255, 255],
    ],
    dtype=np.uint8,
)


def test_glyph_reader_distinguishes_single_zero_from_ten():
    reader = GlyphNumberReader({"0": ZERO, "1": ONE}, min_score=0.8)
    single = np.zeros((15, 30), np.uint8)
    single[5:10, 12:17] = ZERO
    ten = np.zeros((15, 30), np.uint8)
    ten[5:10, 4:7] = ONE
    ten[5:10, 12:17] = ZERO
    assert reader.read(single) == "0"
    assert reader.is_single_zero(single)
    assert reader.read(ten) == "10"
    assert not reader.is_single_zero(ten)


def test_glyph_reader_pauses_on_unlabeled_glyph():
    reader = GlyphNumberReader({"0": ZERO}, min_score=0.95)
    image = np.zeros((15, 30), np.uint8)
    image[5:10, 12:15] = ONE
    with pytest.raises(UnknownGlyph):
        reader.read(image)


def test_win_rate_parser_adds_bonus_and_obeys_strict_greater_than_40():
    reader = GlyphNumberReader({"0": ZERO})
    assert reader.total_percent("25%+10%") == 35
    assert reader.should_fight("40%") is False
    assert reader.should_fight("41%") is True
