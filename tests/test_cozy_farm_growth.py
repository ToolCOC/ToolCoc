from pathlib import Path

import cv2
import numpy as np
import pytest

from gametool.core import Frame, Point, Rect
from gametool.vision import FrameNormalizer


def _panel_frame() -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_step5.jpg"))
    assert image is not None
    return Frame(FrameNormalizer().normalize(image), 0.0, 1)


def _supported_frame() -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_step6.jpg"))
    assert image is not None
    normalized, _ = FrameNormalizer().normalize_with_viewport(
        image, Rect(0, 0, image.shape[1], image.shape[0])
    )
    return Frame(normalized, 0.0, 1)


def _house_frame(index: int) -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_house.jpg"))
    assert image is not None
    return Frame(FrameNormalizer().normalize(image), float(index), index)


def _support_list_frame(index: int) -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_step2.jpg"))
    assert image is not None
    return Frame(FrameNormalizer().normalize(image), float(index), index)


def _search_dialog_frame(index: int) -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_step3.jpg"))
    assert image is not None
    return Frame(FrameNormalizer().normalize(image), float(index), index)


def _growth_runner(threshold: int, uids: tuple[str, ...] = ("33212285",)):
    from gametool.common_vision import make_close_button_detector
    from gametool.config import compile_flow, load_flow
    from gametool.cozy_farm_growth import CozyFarmGrowthRunner
    from gametool.cozy_farm_vision import (
        GrowthPanelReader,
        make_plant_badge_detector,
        make_supported_detector,
    )
    from gametool.engine import ClickGate, GatedInput, Runner
    from gametool.house import make_house_arrival_detector

    class Clock:
        value = 0.0

        def now(self):
            return self.value

    class Input:
        def __init__(self):
            self.taps = []
            self.swipes = []
            self.replacements = []

        def tap(self, point):
            self.taps.append(point)

        def swipe(self, start, end, duration_ms):
            self.swipes.append((start, end))

        def replace_text(self, point, value):
            self.replacements.append((point, value))

    clock = Clock()
    input_control = Input()
    assets = Path(__file__).resolve().parents[1] / "assets"
    flow = load_flow(assets.parent / "config/cozy_farm.yaml", assets)
    base: Runner = compile_flow(
        flow,
        assets,
        GatedInput(input_control, ClickGate(clock, jitter=(0, 0))),
        clock,
        text_value=uids[0],
    )
    runner = CozyFarmGrowthRunner(
        base,
        make_house_arrival_detector(assets),
        make_plant_badge_detector(assets),
        GrowthPanelReader(assets),
        threshold,
        make_supported_detector(assets),
        make_close_button_detector(assets, Rect(205, 875, 130, 80)),
        uids,
    )
    runner.phase = "scan"
    return runner, clock, input_control


def test_growth_panel_reads_supplied_57_percent_and_support_button() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    panel = reader.read(_panel_frame())

    assert panel is not None
    assert panel.percentage == 57
    assert 220 <= panel.support.rect.center.x <= 350
    assert 850 <= panel.support.rect.center.y <= 960


def test_supported_status_and_common_close_icon_match_their_screens() -> None:
    from gametool.common_vision import make_close_button_detector
    from gametool.cozy_farm_vision import make_supported_detector

    assets = Path(__file__).resolve().parents[1] / "assets"
    supported = make_supported_detector(assets)
    close = make_close_button_detector(assets, Rect(205, 875, 130, 80))

    assert supported.detect(_supported_frame()) is not None
    assert supported.detect(_panel_frame()) is None
    assert close.detect(_house_frame(2)) is not None


@pytest.mark.parametrize("scale", [0.9, 1.1])
def test_growth_panel_identifies_same_name_across_ui_scale(scale: float) -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    first = reader.read(_panel_frame())
    image = _panel_frame().image
    scaled = cv2.warpAffine(
        image,
        cv2.getRotationMatrix2D((270, 600), 0, scale),
        (540, 1200),
    )
    second = reader.read(Frame(scaled, 1.0, 2))

    assert first is not None and second is not None
    assert first.name_signature.shape == (70, 275)
    assert np.count_nonzero(first.name_signature) > 1000
    assert reader.same_name(first.name_signature, second.name_signature)


def test_growth_panel_distinguishes_changed_name() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    first = reader.read(_panel_frame())
    changed = _panel_frame().image.copy()
    changed[75:145, 60:335] = (45, 25, 48)
    cv2.putText(
        changed,
        "Another",
        (69, 128),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.15,
        (255, 255, 255),
        3,
        cv2.LINE_AA,
    )
    second = reader.read(Frame(changed, 1.0, 2))

    assert first is not None and second is not None
    assert not reader.same_name(first.name_signature, second.name_signature)


def test_growth_panel_rejects_unreadable_percentage_without_guessing() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader
    from gametool.glyph import UnknownGlyph

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    frame = _panel_frame()
    erased = frame.image.copy()
    erased[705:745, 285:375] = (185, 70, 110)

    with pytest.raises(UnknownGlyph):
        reader.read(Frame(erased, 1.0, 2))


def test_growth_panel_does_not_read_ordinary_house_frame() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_house.jpg"))
    assert image is not None

    assert reader.read(Frame(FrameNormalizer().normalize(image), 0.0, 1)) is None


@pytest.mark.parametrize("scale", [0.9, 1.1])
def test_growth_panel_reads_percentage_when_panel_ui_is_scaled(scale: float) -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    original = _panel_frame().image
    resized = cv2.warpAffine(
        original,
        cv2.getRotationMatrix2D((270, 600), 0, scale),
        (540, 1200),
    )

    result = reader.read(Frame(resized, 1.0, 2))

    assert result is not None
    assert result.percentage == 57


def test_growth_number_reader_accepts_inclusive_boundary_values() -> None:
    from gametool.cozy_farm_vision import GrowthNumberReader

    reader = GrowthNumberReader(Path(__file__).resolve().parents[1] / "assets")
    for value in (57, 219, 220, 221, 999):
        image = np.full((40, 130, 3), (185, 70, 110), dtype=np.uint8)
        cv2.putText(
            image,
            f"+{value}%",
            (3, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        assert reader.read(image) == value


def test_growth_number_reader_rejects_value_without_plus_sign() -> None:
    from gametool.cozy_farm_vision import GrowthNumberReader
    from gametool.glyph import UnknownGlyph

    reader = GrowthNumberReader(Path(__file__).resolve().parents[1] / "assets")
    image = np.full((40, 130, 3), (185, 70, 110), dtype=np.uint8)
    cv2.putText(
        image,
        "57%",
        (3, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )

    with pytest.raises(UnknownGlyph):
        reader.read(image)


def test_growth_equal_to_threshold_waits_for_confirmation_then_resumes_house() -> None:
    runner, clock, input_control = _growth_runner(57)
    clock.value = 0.0
    runner.process(_house_frame(1))
    clock.value = 1.3
    panel = _panel_frame()
    runner.process(Frame(panel.image, 1.3, 2))
    assert runner.finished is False
    assert runner.growth_phase == "await_support_confirmation"
    assert len(input_control.taps) == 2

    clock.value = 2.6
    runner.process(Frame(_supported_frame().image, 2.6, 3))
    clock.value = 3.9
    runner.process(_house_frame(4))

    assert len(input_control.taps) == 3
    assert input_control.taps[0] != input_control.taps[1]
    assert runner.growth_phase == "house"
    assert runner.finished is False
    assert any(event["event"] == "growth_support_confirmed" for event in runner.events)
    assert any(event.get("percentage") == 57 for event in runner.events)


def test_support_click_without_confirmation_pauses_before_next_uid() -> None:
    runner, clock, input_control = _growth_runner(57, ("33212285", "30623618"))
    runner.process(_house_frame(1))
    clock.value = 1.3
    runner.process(Frame(_panel_frame().image, 1.3, 2))
    clock.value = 31.5
    runner.process(Frame(_panel_frame().image, 31.5, 3))

    assert runner.paused_reason == "Tatari support was not confirmed"
    assert len(input_control.taps) == 2
    assert runner.current_uid_index == 0


def test_two_confirmed_supports_in_one_house_continue_scanning() -> None:
    runner, clock, input_control = _growth_runner(57)
    house = _house_frame(1).image
    panel = _panel_frame().image
    supported = _supported_frame().image
    sequence = (house, panel, supported, house, house, panel, supported, house)
    for index, image in enumerate(sequence, 1):
        clock.value = index * 1.3
        runner.process(Frame(image, clock.value, index))

    assert (
        len([event for event in runner.events if event["event"] == "growth_support_confirmed"]) == 2
    )
    assert len(runner.ignored_targets) == 2
    assert runner.ignored_targets[0] != runner.ignored_targets[1]
    assert runner.growth_phase == "house"
    assert runner.finished is False
    assert len(input_control.taps) == 6


def test_exhausted_house_closes_with_common_x_and_enters_next_uid() -> None:
    runner, clock, input_control = _growth_runner(220, ("33212285", "30623618"))
    house = _house_frame(2)
    runner.phase = "await_pan"
    runner.pan_direction = "right"
    runner.pan_stable = 1
    runner.pan_before = house.image.copy()
    clock.value = 1.3

    runner.process(Frame(house.image, 1.3, 2))
    assert runner.paused_reason is None
    assert runner.growth_phase == "exit_house"

    clock.value = 2.6
    runner.process(_house_frame(3))
    assert runner.growth_phase == "await_support_list"
    assert len(input_control.taps) == 1

    clock.value = 3.9
    runner.process(_support_list_frame(4))
    assert runner.current_uid_index == 1
    assert runner.text_value == "30623618"
    assert runner.phase == "search"
    assert runner.finished is False

    clock.value = 5.2
    runner.process(_support_list_frame(5))
    clock.value = 6.5
    runner.process(_search_dialog_frame(6))
    assert input_control.replacements[-1][1] == "30623618"

    second_house = _house_frame(7)
    runner.phase = "await_pan"
    runner.pan_direction = "right"
    runner.pan_stable = 1
    runner.pan_before = second_house.image.copy()
    for index, frame in (
        (7, second_house.image),
        (8, _house_frame(8).image),
        (9, _support_list_frame(9).image),
    ):
        clock.value = index * 1.3
        runner.process(Frame(frame, clock.value, index))

    assert runner.finished_reason == "all_uids_processed"
    assert runner.current_uid_index == 1
    assert len(input_control.replacements) == 1
    assert len(input_control.taps) == 3


def test_exhausted_last_house_returns_to_step_two_then_finishes() -> None:
    runner, clock, input_control = _growth_runner(220, ("33212285",))
    house = _house_frame(2)
    runner.phase = "await_pan"
    runner.pan_direction = "right"
    runner.pan_stable = 1
    runner.pan_before = house.image.copy()
    for index, frame in (
        (2, house.image),
        (3, _house_frame(3).image),
        (4, _support_list_frame(4).image),
    ):
        clock.value = index * 1.3
        runner.process(Frame(frame, clock.value, index))

    assert runner.finished_reason == "all_uids_processed"
    assert runner.current_uid_index == 0
    assert len(input_control.taps) == 1


def test_house_without_marked_tatari_scans_both_edges_and_exits() -> None:
    runner, clock, input_control = _growth_runner(220)

    class NoTarget:
        def detect(self, frame):
            return None

    runner.target = NoTarget()
    runner.phase = "scan"
    house = _house_frame(1).image
    for index in range(1, 10):
        clock.value = index * 1.3
        runner.process(Frame(house, clock.value, index))
    clock.value = 13.0
    runner.process(Frame(_support_list_frame(10).image, clock.value, 10))

    assert len(input_control.swipes) == 4
    assert len(input_control.taps) == 1
    assert runner.finished_reason == "all_uids_processed"


def test_house_exit_pauses_when_common_x_is_not_visible() -> None:
    runner, clock, input_control = _growth_runner(220)
    runner.growth_phase = "exit_house"
    runner.growth_since = 0.0
    clock.value = 31.0

    runner.process(_support_list_frame(2))

    assert runner.paused_reason == "house close button not found"
    assert input_control.taps == []


def test_house_exit_pauses_when_step_two_does_not_return() -> None:
    runner, clock, input_control = _growth_runner(220)
    runner.growth_phase = "await_support_list"
    runner.growth_since = 0.0
    clock.value = 31.0

    runner.process(_house_frame(2))

    assert runner.paused_reason == "support list did not return"
    assert input_control.taps == []


def test_growth_below_threshold_closes_panel_and_selects_another_badge() -> None:
    runner, clock, input_control = _growth_runner(220)
    house = _house_frame(1)
    panel = _panel_frame()
    for index, image in enumerate((house.image, panel.image, house.image, house.image), 1):
        clock.value = (index - 1) * 1.3
        runner.process(Frame(image, clock.value, index))

    assert len(input_control.taps) == 3
    first_badge, outside, second_badge = input_control.taps
    assert isinstance(outside, Point) and outside.x < 60
    assert first_badge != second_badge
    assert runner.finished is False


def test_growth_unreadable_rate_pauses_without_support_tap() -> None:
    runner, clock, input_control = _growth_runner(220)
    runner.process(_house_frame(1))
    panel = _panel_frame().image.copy()
    panel[705:745, 285:375] = (185, 70, 110)
    clock.value = 1.3
    runner.process(Frame(panel, 1.3, 2))

    assert runner.paused_reason is not None
    assert len(input_control.taps) == 1


def test_three_rejected_badges_are_not_selected_twice_before_panning() -> None:
    runner, clock, input_control = _growth_runner(220)
    house = _house_frame(1).image
    panel = _panel_frame().image
    images = (
        house,
        panel,
        house,
        house,
        panel,
        house,
        house,
        panel,
        house,
        house,
    )
    for index, image in enumerate(images, 1):
        clock.value = (index - 1) * 1.3
        runner.process(Frame(image, clock.value, index))

    badges = [point for point in input_control.taps if point.x >= 60]
    assert len(badges) == 3
    assert len(set(badges)) == 3
    assert len(input_control.swipes) == 1


def test_seen_tatari_name_and_nearby_position_marks_repeat_panel() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    runner, clock, input_control = _growth_runner(220)
    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    result = reader.read(_panel_frame())
    assert result is not None
    runner.ignored_targets = [Point(160, 540)]
    runner.seen_names = [result.name_signature]
    runner.last_target_point = Point(195, 540)
    runner.growth_phase = "await_panel"
    runner.finished_reason = "house_target_selected"
    clock.value = 1.3

    runner.process(Frame(_panel_frame().image, 1.3, 2))

    assert any(event["event"] == "growth_duplicate" for event in runner.events)
    assert not any(event["event"] == "growth_rejected" for event in runner.events)
    assert len(input_control.taps) == 1


def test_same_tatari_name_at_distant_badge_is_a_separate_target() -> None:
    from gametool.cozy_farm_vision import GrowthPanelReader

    runner, clock, input_control = _growth_runner(220)
    reader = GrowthPanelReader(Path(__file__).resolve().parents[1] / "assets")
    result = reader.read(_panel_frame())
    assert result is not None
    runner.ignored_targets = [Point(160, 540)]
    runner.seen_names = [result.name_signature]
    runner.last_target_point = Point(375, 625)
    runner.growth_phase = "await_panel"
    runner.finished_reason = "house_target_selected"
    clock.value = 1.3

    runner.process(Frame(_panel_frame().image, 1.3, 2))

    assert any(event["event"] == "growth_rejected" for event in runner.events)
    assert not any(event["event"] == "growth_duplicate" for event in runner.events)
    assert len(input_control.taps) == 1
