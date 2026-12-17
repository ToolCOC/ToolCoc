from pathlib import Path

import cv2
import numpy as np
import pytest
from gametool.core import Frame, Rect
from gametool.features.rally.vision import RallySlotReader, RallyTarget, RallyVision
from gametool.vision.templates import FrameNormalizer

ROOT = Path(__file__).resolve().parents[1]


def captured(name: str) -> Frame:
    image = cv2.imread(str(ROOT / "tests/fixtures/rally" / f"{name}.png"))
    return Frame(FrameNormalizer().normalize(image), 0, 1)


def test_map_requires_alliance_label_and_targets_the_chat_button():
    vision = RallyVision(ROOT / "assets")
    frame = captured("map")
    assert vision.screen(frame) == "map"
    button = vision.nav_point(frame, "open_chat")
    assert button is not None and 470 < button.x < 530 and 720 < button.y < 780
    frame.image[790:920, 415:] = 0
    assert vision.screen(frame) != "map"
    assert vision.nav_point(frame, "open_chat") is None


def test_sand_maze_map_is_recognized_and_can_open_chat():
    vision = RallyVision(ROOT / "assets")
    frame = captured("sand_maze_map")
    assert vision.screen(frame) == "map"
    button = vision.nav_point(frame, "open_chat")
    assert button is not None and 475 <= button.x <= 525 and 731 <= button.y <= 768


def test_green_full_button_is_read_from_the_correct_chat_card():
    vision = RallyVision(ROOT / "assets")
    frame = captured("chat_full")
    assert vision.screen(frame) == "chat"
    targets = vision.joins(frame, "chat")
    assert len(targets) == 1
    assert targets[0].slots == (4, 4)
    assert targets[0].full
    assert vision.result(frame, "chat", targets[0]) == "unavailable"
    assert vision.slots.read(frame.image[730:795, 260:385]) == (1, 4)
    assert vision.confirm_point(frame) is None


@pytest.mark.parametrize("screen", ["chat", "list"])
def test_result_requires_status_on_the_same_rally_card(screen):
    vision = RallyVision(ROOT / "assets")
    frame = captured("chat_full")
    joined_bounds = Rect(279, 553, 94, 26)
    visible_anchor = vision._anchor(frame.image, joined_bounds, screen)
    joined = RallyTarget(joined_bounds, visible_anchor)
    assert vision.result(frame, screen, joined) == "joined"
    another_card = RallyTarget(joined_bounds, b"other rally")
    assert vision.result(frame, screen, another_card) == "unknown"

    frame.image[537:595, 190:469] = 140
    assert vision.result(frame, screen, joined) == "unknown"


def test_detail_requires_positive_join_status():
    vision = RallyVision(ROOT / "assets")
    frame = captured("detail_pending_approval")
    assert vision.screen(frame) == "detail"
    prior = RallyTarget(Rect(242, 875, 90, 34), b"prior detail")
    assert vision.result(frame, "detail", prior) == "joined"

    button = cv2.imread(str(ROOT / "assets/common/btn_join.png"))
    button = cv2.resize(button, None, fx=0.6, fy=0.6)
    height, width = button.shape[:2]
    frame.image[870 : 870 + height, 100 : 100 + width] = button
    assert vision.result(frame, "detail", prior) == "still_available"

    frame.image[857:937, 84:534] = 0
    assert vision.result(frame, "detail", prior) == "unknown"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("4/4", (4, 4)), ("8/8", (8, 8)), ("12/12", (12, 12)), ("30/30", (30, 30)),
     ("31/30", (31, 30)),
     ("1/4", (1, 4)), ("8/12", (8, 12)), ("29/30", (29, 30)), ("12", None)],
)
def test_slot_reader_reads_both_numbers(text, expected):
    reader = RallySlotReader(ROOT / "assets/rally")
    crop = np.full((31, 130), 255, np.uint8)
    cv2.putText(crop, text, (2, 23), cv2.FONT_HERSHEY_DUPLEX, 0.7, 0, 2)
    assert reader.read_text(crop) == expected


def test_green_confirm_is_independent_of_the_popup_title():
    vision = RallyVision(ROOT / "assets")
    image = np.full((960, 540, 3), 30, dtype=np.uint8)
    button = cv2.imread(str(ROOT / "assets/common/btn_confirm.png"))
    button = cv2.resize(button, None, fx=0.6, fy=0.6)
    h, w = button.shape[:2]
    image[610 : 610 + h, 201 : 201 + w] = button
    frame = Frame(image, 0, 1)
    confirm = vision.confirm_point(frame)
    assert confirm and abs(confirm.x - 266) <= 2 and abs(confirm.y - 627) <= 2
    image[:] = cv2.cvtColor(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    assert vision.confirm_point(frame) is None


def test_attack_unavailable_popup_targets_confirm_button():
    vision = RallyVision(ROOT / "assets")
    button = vision.confirm_point(captured("attack_unavailable"))
    assert button is not None and 260 <= button.x <= 280 and 594 <= button.y <= 617
