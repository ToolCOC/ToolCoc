import ctypes
from pathlib import Path
from threading import Event

import cv2
import numpy as np
import pytest

from gametool.adapters import AdbInput
from gametool.core import Frame, Match, Point, Rect
from gametool.desktop import StopAwareInput, StopRequested
from gametool.engine import ClickGate, ClickTooSoon, GatedInput, Runner
from gametool.vision import FrameNormalizer


def _house_frame() -> Frame:
    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_house.jpg"))
    assert image is not None
    return Frame(FrameNormalizer().normalize(image), 0.0, 1)


def test_house_detectors_recognize_like_and_plant_badges() -> None:
    from gametool.cozy_farm_vision import make_plant_badge_detector
    from gametool.house import make_house_arrival_detector

    assets = Path(__file__).resolve().parents[1] / "assets"
    like = make_house_arrival_detector(assets)
    plant = make_plant_badge_detector(assets)
    house = _house_frame()
    like_match = like.detect(house)
    first_plant = plant.detect(house)
    assert like_match is not None
    assert 445 <= like_match.rect.center.x <= 525
    assert 1025 <= like_match.rect.center.y <= 1130
    assert first_plant is not None
    assert any(
        abs(first_plant.rect.center.x - x) <= 20 and abs(first_plant.rect.center.y - y) <= 20
        for x, y in ((159, 538), (375, 625), (354, 1110))
    )

    second_view = house.image.copy()
    second_view[590:655, 350:410] = 0
    second_plant = plant.detect(Frame(second_view, 1.0, 2))
    assert second_plant is not None
    assert 145 <= second_plant.rect.center.x <= 175
    assert 525 <= second_plant.rect.center.y <= 560

    blank = Frame(np.zeros_like(house.image), 2.0, 3)
    assert like.detect(blank) is None
    assert plant.detect(blank) is None

    previous = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_step3.jpg"))
    assert previous is not None
    assert like.detect(Frame(FrameNormalizer().normalize(previous), 3.0, 4)) is None


def test_house_arrival_detects_like_button_on_avd() -> None:
    from gametool.house import make_house_arrival_detector

    image = cv2.imread(str(Path(__file__).parent / "fixtures/cozy_farm_avd_house.png"))
    assert image is not None
    detector = make_house_arrival_detector(Path(__file__).resolve().parents[1] / "assets")

    match = detector.detect(Frame(image, 0.0, 1))

    assert match is not None
    assert 440 <= match.rect.center.x <= 525
    assert 785 <= match.rect.center.y <= 900


def test_house_like_anchor_ignores_background_outside_button() -> None:
    from gametool.house import make_house_arrival_detector

    like = make_house_arrival_detector(Path(__file__).resolve().parents[1] / "assets")
    house = _house_frame()
    match = like.detect(house)
    assert match is not None
    changed = house.image.copy()
    rect = match.rect
    yy, xx = np.ogrid[: rect.h, : rect.w]
    button_or_label = (
        (xx - rect.w / 2) ** 2 / (rect.w * 0.47) ** 2
        + (yy - rect.h * 0.4) ** 2 / (rect.h * 0.4) ** 2
        <= 1
    ) | ((yy > rect.h * 0.66) & (xx > rect.w * 0.1) & (xx < rect.w * 0.9))
    patch = changed[rect.y : rect.y + rect.h, rect.x : rect.x + rect.w]
    patch[~button_or_label] = (255, 0, 255)

    assert like.detect(Frame(changed, 1.0, 2)) is not None


def test_plant_badge_detector_handles_zoomed_views_without_matching_other_decor() -> None:
    from gametool.cozy_farm_vision import make_plant_badge_detector

    plant = make_plant_badge_detector(Path(__file__).resolve().parents[1] / "assets")
    house = _house_frame()
    for index, scale in enumerate((0.9, 0.7, 0.6), 2):
        zoomed = cv2.warpAffine(
            house.image,
            cv2.getRotationMatrix2D((270, 600), 0, scale),
            (540, 1200),
        )
        assert plant.detect(Frame(zoomed, float(index), index)) is not None

    no_badges = house.image.copy()
    no_badges[510:575, 135:190] = 0
    no_badges[590:655, 350:410] = 0
    no_badges[1080:1140, 325:385] = 0
    assert plant.detect(Frame(no_badges, 5.0, 5)) is None


def test_plant_badge_detector_finds_badge_near_lower_edge() -> None:
    from gametool.cozy_farm_vision import make_plant_badge_detector

    plant = make_plant_badge_detector(Path(__file__).resolve().parents[1] / "assets")
    house = _house_frame()
    only_lower_badge = house.image.copy()
    only_lower_badge[510:575, 135:190] = 0
    only_lower_badge[590:655, 350:410] = 0

    match = plant.detect(Frame(only_lower_badge, 1.0, 2))

    assert match is not None
    assert 340 <= match.rect.center.x <= 380
    assert 1090 <= match.rect.center.y <= 1130


def test_zoom_uses_host_control_and_shares_the_action_gate() -> None:
    class Clock:
        value = 0.0

        def now(self) -> float:
            return self.value

    calls = []
    adb_input = AdbInput(object(), object(), zoom_out=lambda: calls.append("F5"))
    clock = Clock()
    gated = GatedInput(StopAwareInput(adb_input, Event()), ClickGate(clock, jitter=(0, 0)))

    gated.zoom_out()
    with pytest.raises(ClickTooSoon):
        gated.zoom_out()
    clock.value = 1.0
    gated.zoom_out()

    assert calls == ["F5", "F5"]


def test_stop_prevents_zoom_before_host_key_is_sent() -> None:
    calls = []
    stopped = Event()
    stopped.set()
    control = StopAwareInput(
        AdbInput(object(), object(), zoom_out=lambda: calls.append("F5")), stopped
    )

    with pytest.raises(StopRequested):
        control.zoom_out()

    assert calls == []


def test_windows_zoom_sends_f5_to_foreground_ldplayer() -> None:
    from gametool.windows import LdPlayerZoom, _Input

    class User32:
        def __init__(self):
            self.foreground = 7
            self.sent = []

        def GetForegroundWindow(self):
            return self.foreground

        def GetAncestor(self, hwnd, flag):
            assert flag == 2
            return hwnd

        def SetForegroundWindow(self, hwnd):
            self.foreground = hwnd
            return 1

        def SendInput(self, count, pointer, size):
            events = ctypes.cast(pointer, ctypes.POINTER(_Input * count)).contents
            self.sent.extend(
                (event.type, event.data.keyboard.wVk, event.data.keyboard.dwFlags)
                for event in events
            )
            return count

    user32 = User32()
    LdPlayerZoom(42, user32=user32).zoom_out()

    assert user32.foreground == 42
    assert user32.sent == [(1, 0x74, 0), (1, 0x74, 2)]


def test_windows_zoom_focuses_ldplayer_root_when_capture_uses_child_window() -> None:
    from gametool.windows import LdPlayerZoom

    class User32:
        def __init__(self):
            self.foreground = 5
            self.focused = []

        def GetAncestor(self, hwnd, flag):
            assert (hwnd, flag) == (99, 2)
            return 42

        def GetForegroundWindow(self):
            return self.foreground

        def SetForegroundWindow(self, hwnd):
            self.focused.append(hwnd)
            self.foreground = hwnd
            return 1

        def SendInput(self, count, pointer, size):
            return count

    user32 = User32()
    LdPlayerZoom(99, user32=user32).zoom_out()

    assert user32.focused == [42]


def test_camera_motion_separates_zoom_pan_and_small_animation() -> None:
    from gametool.house import estimate_camera_motion

    image = np.random.default_rng(9).integers(0, 256, (1200, 540, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (5, 5), 0)
    zoomed = cv2.warpAffine(image, cv2.getRotationMatrix2D((270, 600), 0, 0.88), (540, 1200))
    panned = cv2.warpAffine(image, np.float32([[1, 0, 70], [0, 1, 0]]), (540, 1200))
    animated = image.copy()
    animated[550:605, 235:290] = 0

    zoom_motion = estimate_camera_motion(image, zoomed)
    pan_motion = estimate_camera_motion(image, panned)
    still_motion = estimate_camera_motion(image, animated)

    assert zoom_motion is not None and abs(zoom_motion.scale - 0.88) < 0.04
    assert pan_motion is not None and abs(pan_motion.dx - 70) < 12
    assert still_motion is not None and abs(still_motion.scale - 1) < 0.02
    assert abs(still_motion.dx) < 4
    assert estimate_camera_motion(np.zeros_like(image), image) is None


def test_house_runner_zoom_reaches_limit_then_taps_one_badge() -> None:
    from gametool.house import HouseScanRunner

    class Clock:
        value = 0.0

        def now(self) -> float:
            return self.value

    class Input:
        def __init__(self):
            self.taps = []
            self.swipes = []
            self.zooms = 0

        def tap(self, point):
            self.taps.append(point)

        def swipe(self, start, end, duration_ms):
            self.swipes.append((start, end))

        def zoom_out(self):
            self.zooms += 1

    class Detector:
        def __init__(self, active_from, rect):
            self.active_from = active_from
            self.rect = rect

        def detect(self, frame):
            return Match(1.0, self.rect) if frame.index >= self.active_from else None

    clock = Clock()
    inner = Input()
    gate = GatedInput(inner, ClickGate(clock, jitter=(0, 0)))
    base = Runner(
        {
            "profile_support": {
                "detectors": [Detector(1, Rect(450, 500, 40, 40))],
                "action": {"type": "click"},
                "session_end": True,
            }
        },
        [],
        gate,
        clock,
    )
    runner = HouseScanRunner(
        base,
        Detector(2, Rect(455, 1030, 60, 80)),
        Detector(9, Rect(360, 615, 20, 20)),
        entry_screen="profile_support",
    )
    image = np.random.default_rng(10).integers(0, 256, (1200, 540, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (5, 5), 0)
    zoomed = cv2.warpAffine(image, cv2.getRotationMatrix2D((270, 600), 0, 0.88), (540, 1200))
    for index, current in enumerate(
        [image, image, image, zoomed, zoomed, zoomed, zoomed, zoomed, zoomed], 1
    ):
        clock.value = (index - 1) * 1.3
        runner.process(Frame(current, clock.value, index))

    assert inner.zooms == 3
    assert inner.swipes == []
    assert inner.taps == [Point(470, 520), Point(370, 625)]
    assert runner.finished is True
    assert runner.finished_reason == "house_target_selected"
    runner.process(Frame(zoomed, 20.0, 10))
    assert len(inner.taps) == 2


def test_house_runner_pauses_if_zoom_never_changes_from_entry_scale() -> None:
    from gametool.house import HouseScanRunner

    class Clock:
        value = 0.0

        def now(self) -> float:
            return self.value

    class Input:
        def __init__(self):
            self.zooms = 0
            self.taps = []

        def zoom_out(self):
            self.zooms += 1

        def tap(self, point):
            self.taps.append(point)

    class Detector:
        def __init__(self, first_index, rect):
            self.first_index = first_index
            self.rect = rect

        def detect(self, frame):
            return Match(1.0, self.rect) if frame.index >= self.first_index else None

    clock = Clock()
    inner = Input()
    base = Runner(
        {
            "profile_support": {
                "detectors": [Detector(1, Rect(450, 500, 40, 40))],
                "action": {"type": "click"},
                "session_end": True,
            }
        },
        [],
        GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock,
    )
    runner = HouseScanRunner(
        base,
        Detector(2, Rect(455, 1030, 60, 80)),
        Detector(7, Rect(360, 615, 20, 20)),
        entry_screen="profile_support",
    )
    image = np.random.default_rng(19).integers(0, 256, (1200, 540, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (5, 5), 0)
    for index in range(1, 8):
        clock.value = (index - 1) * 1.3
        runner.process(Frame(image, clock.value, index))

    assert inner.zooms == 2
    assert inner.taps == [Point(470, 520)]
    assert runner.paused_reason == "LDPlayer zoom did not respond"


def test_house_runner_scans_both_camera_edges_before_reporting_no_target() -> None:
    from gametool.house import HouseScanRunner

    class Clock:
        value = 0.0

        def now(self):
            return self.value

    class Input:
        def __init__(self):
            self.swipes = []
            self.taps = []

        def swipe(self, start, end, duration_ms):
            self.swipes.append((start, end, duration_ms))

        def tap(self, point):
            self.taps.append(point)

    class NoTarget:
        def detect(self, frame):
            return None

    clock = Clock()
    inner = Input()
    gate = GatedInput(inner, ClickGate(clock, jitter=(0, 0)))
    base = Runner({"entry": {"detectors": [], "action": {"type": "click"}}}, [], gate, clock)
    runner = HouseScanRunner(base, NoTarget(), NoTarget(), entry_screen="entry")
    runner.phase = "scan"
    image = np.random.default_rng(12).integers(0, 256, (1200, 540, 3), dtype=np.uint8)
    image = cv2.GaussianBlur(image, (5, 5), 0)
    moved = cv2.warpAffine(image, np.float32([[1, 0, 70], [0, 1, 0]]), (540, 1200))
    sequence = [image, moved, moved, moved, moved, moved, moved, image, image, image, image, image]
    for index, current in enumerate(sequence, 1):
        clock.value = (index - 1) * 1.3
        runner.process(Frame(current, clock.value, index))

    assert len(inner.swipes) == 6
    assert inner.swipes[0][0].x < inner.swipes[0][1].x
    assert inner.swipes[-1][0].x > inner.swipes[-1][1].x
    assert inner.taps == []
    assert runner.paused_reason == "house target not found"


def test_house_runner_taps_target_found_after_pan_once() -> None:
    from gametool.house import HouseScanRunner

    class Clock:
        value = 0.0

        def now(self):
            return self.value

    class Input:
        def __init__(self):
            self.swipes = []
            self.taps = []

        def swipe(self, start, end, duration_ms):
            self.swipes.append((start, end))

        def tap(self, point):
            self.taps.append(point)

    class Detector:
        def detect(self, frame):
            return Match(0.96, Rect(250, 500, 20, 20)) if frame.index >= 2 else None

    clock = Clock()
    inner = Input()
    base = Runner(
        {"entry": {"detectors": [], "action": {"type": "click"}}},
        [],
        GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock,
    )
    runner = HouseScanRunner(base, Detector(), Detector(), entry_screen="entry")
    runner.phase = "scan"
    image = np.zeros((1200, 540, 3), np.uint8)

    runner.process(Frame(image, 0.0, 1))
    clock.value = 1.3
    runner.process(Frame(image, 1.3, 2))
    clock.value = 2.6
    runner.process(Frame(image, 2.6, 3))

    assert len(inner.swipes) == 1
    assert inner.taps == [Point(260, 510)]
    assert runner.finished_reason == "house_target_selected"


def test_house_scanner_handles_more_than_three_marked_tatari() -> None:
    from gametool.house import HouseScanRunner

    class Clock:
        value = 0.0

        def now(self):
            return self.value

    class Input:
        def __init__(self):
            self.taps = []
            self.swipes = []

        def tap(self, point):
            self.taps.append(point)

        def swipe(self, start, end, duration_ms):
            self.swipes.append((start, end))

    points = (
        Point(80, 300),
        Point(170, 350),
        Point(260, 400),
        Point(350, 450),
        Point(440, 500),
    )

    class Detector:
        def detect(self, frame):
            for point in points:
                if frame.image[point.y, point.x, 0] == 255:
                    return Match(1.0, Rect(point.x - 5, point.y - 5, 10, 10))
            return None

    clock = Clock()
    inner = Input()
    base = Runner({}, [], GatedInput(inner, ClickGate(clock, jitter=(0, 0))), clock)
    runner = HouseScanRunner(base, Detector(), Detector(), entry_screen="entry")
    runner.phase = "scan"
    image = np.zeros((1200, 540, 3), dtype=np.uint8)
    for point in points:
        image[point.y - 5 : point.y + 5, point.x - 5 : point.x + 5] = 255

    for index in range(1, 6):
        clock.value = index * 1.3
        runner.process(Frame(image, clock.value, index))
        runner.resume_after_target()
    clock.value = 7.8
    runner.process(Frame(image, clock.value, 6))

    assert inner.taps == list(points)
    assert len(inner.swipes) == 1
