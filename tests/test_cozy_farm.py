import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from gametool.config import compile_flow, load_flow
from gametool.core import Frame, Point
from gametool.engine import ClickGate, GatedInput
from gametool.vision import FrameNormalizer


class Clock:
    def __init__(self) -> None:
        self.time = 0.0

    def now(self) -> float:
        return self.time


class RecordingInput:
    def __init__(self) -> None:
        self.taps: list[Point] = []
        self.replacements: list[tuple[Point, str]] = []

    def tap(self, point: Point) -> None:
        self.taps.append(point)

    def replace_text(self, point: Point, value: str) -> None:
        self.replacements.append((point, value))

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        raise AssertionError("CozyFarm flow must not swipe")


def _runner():
    flow = load_flow(
        Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml",
        Path(__file__).resolve().parents[1] / "assets",
    )
    clock = Clock()
    input_control = RecordingInput()
    runner = compile_flow(
        flow,
        Path(__file__).resolve().parents[1] / "assets",
        GatedInput(input_control, ClickGate(clock)),
        clock,
        text_value="33212285",
    )
    return flow, runner, input_control, clock


def _home_frame() -> Frame:
    source = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_home.jpg")
    )
    assert source is not None
    image = FrameNormalizer().normalize(source)
    assert image.shape == (1200, 540, 3)
    return Frame(image, 0.0, 1)


def _support_panel_frame() -> Frame:
    source = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step2.jpg")
    )
    assert source is not None
    image = FrameNormalizer().normalize(source)
    assert image.shape == (1170, 540, 3)
    return Frame(image, 2.0, 3)


def _search_dialog_frame() -> Frame:
    source = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step3.jpg")
    )
    assert source is not None
    image = FrameNormalizer().normalize(source)
    assert image.shape == (1170, 540, 3)
    return Frame(image, 4.0, 4)


@pytest.mark.parametrize(
    ("screen", "filename"),
    [
        ("init", "cozy_farm_avd_home.png"),
        ("support_search", "cozy_farm_avd_step2.png"),
        ("uid_entry", "cozy_farm_avd_step3.png"),
        ("uid_search", "cozy_farm_avd_step3.png"),
    ],
)
def test_cozy_farm_detects_real_avd_at_standard_resolution(screen: str, filename: str) -> None:
    _, runner, _, _ = _runner()
    image = cv2.imread(str(Path(__file__).parent / "fixtures" / filename))
    assert image is not None
    assert image.shape == (1920, 1080, 3)
    frame = Frame(FrameNormalizer().normalize(image), 0.0, 1)

    assert runner.screens[screen]["detectors"][0].detect(frame) is not None


def test_cozy_farm_detects_home_in_saved_avd_pause_capture() -> None:
    _, runner, _, _ = _runner()
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_avd_home_changed.png"))
    assert image is not None
    assert image.shape == (960, 540, 3)

    detector = runner.screens["init"]["detectors"][0]
    assert detector.detect(Frame(image, 0.0, 1)) is not None
    other = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_avd_step2.png"))
    assert other is not None
    assert detector.detect(Frame(FrameNormalizer().normalize(other), 0.0, 2)) is None


def test_cozy_farm_init_finds_support_only_on_home_screen() -> None:
    flow, runner, _, _ = _runner()
    assert flow.module == "cozy_farm"
    assert list(flow.screens) == [
        "init",
        "support_search",
        "uid_entry",
        "uid_search",
        "profile_support",
    ]
    assert flow.screens["init"].session_end is False
    assert flow.screens["init"].next == ["support_search"]
    assert flow.screens["support_search"].session_end is False
    assert flow.screens["profile_support"].session_end is True

    detector = runner.screens["init"]["detectors"][0]
    match = detector.detect(_home_frame())
    assert match is not None
    assert 440 <= match.rect.center.x <= 525
    assert 1010 <= match.rect.center.y <= 1130
    assert detector.detect(Frame(np.zeros((1200, 540, 3), np.uint8), 0.0, 2)) is None


def test_cozy_farm_clicks_support_search_uid_and_profile_support() -> None:
    _, runner, input_control, clock = _runner()
    frame = _home_frame()

    runner.process(frame)
    runner.process(Frame(frame.image, 0.1, 2))

    assert len(input_control.taps) == 1
    assert 440 <= input_control.taps[0].x <= 525
    assert 1010 <= input_control.taps[0].y <= 1130
    assert runner.finished is False

    clock.time = 2.0
    runner.process(_support_panel_frame())

    assert len(input_control.taps) == 2
    assert 460 <= input_control.taps[1].x <= 525
    assert 385 <= input_control.taps[1].y <= 460
    assert runner.finished is False

    dialog = _search_dialog_frame()
    clock.time = 4.0
    runner.process(dialog)
    assert len(input_control.replacements) == 1
    point, uid = input_control.replacements[0]
    assert uid == "33212285"
    assert 175 <= point.x <= 265
    assert 465 <= point.y <= 545

    clock.time = 5.3
    runner.process(Frame(dialog.image, 5.3, 5))
    assert len(input_control.taps) == 3
    assert 455 <= input_control.taps[2].x <= 525
    assert 480 <= input_control.taps[2].y <= 550

    no_profile = dialog.image.copy()
    no_profile[550:630, 350:530] = 0
    clock.time = 6.6
    runner.process(Frame(no_profile, 6.6, 6))
    assert len(input_control.taps) == 3
    assert runner.finished is False

    clock.time = 7.9
    runner.process(Frame(dialog.image, 7.9, 7))
    assert len(input_control.taps) == 4
    assert 370 <= input_control.taps[3].x <= 515
    assert 560 <= input_control.taps[3].y <= 625
    assert runner.finished is True
    assert runner.finished_reason == "profile_support"


def test_cozy_farm_step3_detectors_find_only_their_targets() -> None:
    _, runner, _, _ = _runner()
    dialog = _search_dialog_frame()
    for name in ("uid_entry", "uid_search", "profile_support"):
        detector = runner.screens[name]["detectors"][0]
        assert detector.detect(dialog) is not None
        assert detector.detect(_support_panel_frame()) is None
        assert detector.detect(Frame(np.zeros_like(dialog.image), 0.0, 7)) is None


def test_cozy_farm_requires_uid_before_compiling() -> None:
    flow = load_flow(
        Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml",
        Path(__file__).resolve().parents[1] / "assets",
    )
    clock = Clock()
    with pytest.raises(ValueError, match="Text action requires a value"):
        compile_flow(
            flow,
            Path(__file__).resolve().parents[1] / "assets",
            GatedInput(RecordingInput(), ClickGate(clock)),
            clock,
        )


def test_cozy_farm_search_icon_only_matches_support_panel() -> None:
    _, runner, _, _ = _runner()
    detector = runner.screens["support_search"]["detectors"][0]

    match = detector.detect(_support_panel_frame())

    assert match is not None
    assert 460 <= match.rect.center.x <= 525
    assert 385 <= match.rect.center.y <= 460
    assert detector.detect(_home_frame()) is None
    assert detector.detect(Frame(np.zeros((1170, 540, 3), np.uint8), 0.0, 4)) is None


def test_cozy_farm_does_not_click_search_before_support() -> None:
    _, runner, input_control, clock = _runner()
    clock.time = 2.0

    runner.process(_support_panel_frame())

    assert input_control.taps == []
    assert runner.finished is False


def test_cozy_farm_init_rejects_icon_without_support_label() -> None:
    _, runner, _, _ = _runner()
    frame = _home_frame()
    image = frame.image.copy()
    image[1084:1125, 440:535] = 0

    assert runner.screens["init"]["detectors"][0].detect(Frame(image, 0.0, 2)) is None


def test_cozy_farm_flow_requires_its_template(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="btn_support.png"):
        load_flow(Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml", tmp_path)


def test_cozy_farm_flow_requires_search_template(tmp_path: Path) -> None:
    (tmp_path / "cozy_farm").mkdir()
    shutil.copyfile(
        Path(__file__).resolve().parents[1] / "assets/cozy_farm/btn_support.png",
        tmp_path / "cozy_farm/btn_support.png",
    )

    with pytest.raises(FileNotFoundError, match="btn_search.png"):
        load_flow(Path(__file__).resolve().parents[1] / "config/cozy_farm.yaml", tmp_path)
