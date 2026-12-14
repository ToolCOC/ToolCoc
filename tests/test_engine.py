import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pytest
from gametool.core import Frame, Match, Point, Rect
from gametool.features.artifact_adventure.engine import ClickGate, ClickTooSoon, GatedInput, Runner
from gametool.vision.templates import ColorResult


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def now(self):
        return self.value


class FakeInput:
    def __init__(self):
        self.taps = []
        self.replacements = []

    def tap(self, point):
        self.taps.append(point)

    def replace_text(self, point, value):
        self.replacements.append((point, value))


@pytest.mark.parametrize(
    ("mode", "color", "expected_x"),
    [
        ("yellow", "green", 390),
        ("yellow", "yellow", 140),
        ("yellow", "red", 140),
        ("red", "green", 390),
        ("red", "yellow", 390),
        ("red", "red", 140),
        ("never", "green", 390),
        ("never", "yellow", 390),
        ("never", "red", 390),
    ],
)
def test_choice_retreat_policy(mode: str, color: str, expected_x: int):
    class Classifier:
        def classify(self, image, rect=None):
            return ColorResult(color, 0, 1000)

    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "choice": {
                "detectors": [
                    StubDetector(Rect(100, 730, 80, 20)),
                    StubDetector(Rect(330, 730, 120, 20)),
                ],
                "decide": {
                    "classifier": Classifier(),
                    "relative_to": 1,
                    "rect": (-30, 90, 197, 28),
                    "map": {"green": 1, "yellow": 1, "red": 0},
                },
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        retreat_at=mode,
    )

    runner.process(Frame(np.zeros((960, 540, 3), np.uint8), 0, 1))

    assert inner.taps == [Point(expected_x, 740)]


def test_gate_allows_first_click_then_enforces_one_second_for_all_actions():
    clock = FakeClock()
    inner = FakeInput()
    input_control = GatedInput(inner, ClickGate(clock, jitter=(0, 0)))
    input_control.tap(Point(1, 2))
    clock.value = 0.999
    with pytest.raises(ClickTooSoon):
        input_control.tap(Point(3, 4))
    assert len(inner.taps) == 1
    clock.value = 1.0
    input_control.tap(Point(3, 4))
    assert inner.taps == [Point(1, 2), Point(3, 4)]


def test_gate_counts_uid_replacement_as_one_controlled_click():
    clock = FakeClock()
    inner = FakeInput()
    input_control = GatedInput(inner, ClickGate(clock, jitter=(0, 0)))

    input_control.replace_text(Point(230, 510), "33212285")
    clock.value = 0.5
    with pytest.raises(ClickTooSoon):
        input_control.tap(Point(480, 510))

    assert inner.replacements == [(Point(230, 510), "33212285")]
    assert inner.taps == []


def test_runner_replaces_uid_then_clicks_search_on_same_dialog():
    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "uid_entry": {
                "detectors": [StubDetector(Rect(200, 400, 100, 40))],
                "action": {"type": "replace_text", "offset": [-20, 80]},
                "expect_change": False,
                "next": ["uid_search"],
            },
            "uid_search": {
                "detectors": [StubDetector(Rect(460, 480, 60, 60))],
                "action": {"type": "click"},
                "requires_previous": "uid_entry",
                "session_end": True,
            },
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        text_value="33212285",
    )
    image = np.zeros((960, 540, 3), np.uint8)

    runner.process(Frame(image, 0.0, 1))
    clock.value = 1.0
    runner.process(Frame(image, 1.0, 2))

    assert inner.replacements == [(Point(230, 500), "33212285")]
    assert inner.taps == [Point(490, 510)]
    assert runner.finished_reason == "uid_search"


@dataclass
class StubDetector:
    rect: Rect
    active: bool = True
    calls: int = 0

    def detect(self, frame):
        self.calls += 1
        return Match(1.0, self.rect) if self.active else None


def test_runner_waits_for_screen_change_and_interrupt_uses_same_gate():
    clock = FakeClock()
    inner = FakeInput()
    main = StubDetector(Rect(100, 200, 40, 20))
    popup = StubDetector(Rect(300, 400, 40, 20), False)
    runner = Runner(
        screens={"advance": {"detectors": [main], "action": {"type": "click"}}},
        interrupts=[{"name": "claim", "detectors": [popup], "action": {"type": "click"}}],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        change_timeout_s=5,
        max_retries=2,
    )
    frame = Frame(np.zeros((960, 540, 3), np.uint8), 0, 1)
    runner.process(frame)
    assert inner.taps == [Point(120, 210)]
    clock.value = 1.1
    runner.process(Frame(frame.image, 1.1, 2))
    assert len(inner.taps) == 1
    popup.active = True
    runner.process(Frame(frame.image, 1.1, 3))
    assert inner.taps[-1] == Point(320, 410)
    clock.value = 1.5
    runner.process(Frame(frame.image, 1.5, 4))
    assert len(inner.taps) == 2


def test_runner_pauses_after_bounded_retries():
    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "advance": {
                "detectors": [StubDetector(Rect(0, 0, 20, 20))],
                "action": {"type": "click"},
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        change_timeout_s=2,
        max_retries=2,
    )
    image = np.zeros((960, 540, 3), np.uint8)
    for index, tick in enumerate([0, 2.1, 4.2, 6.3], 1):
        clock.value = tick
        runner.process(Frame(image, tick, index))
    assert len(inner.taps) == 3
    assert runner.paused_reason == "advance did not change after 2 retries"


def test_runner_retries_once_screen_when_click_did_not_change_it():
    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "init": {
                "detectors": [StubDetector(Rect(100, 200, 40, 20))],
                "action": {"type": "click"},
                "once": True,
                "next": ["bite"],
            },
            "bite": {
                "detectors": [StubDetector(Rect(300, 400, 40, 20), False)],
                "action": {"type": "click"},
            },
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        change_timeout_s=2,
        max_retries=2,
    )
    image = np.zeros((960, 540, 3), np.uint8)

    for index, tick in enumerate([0, 2.1, 4.2, 6.3], 1):
        clock.value = tick
        runner.process(Frame(image, tick, index))

    assert inner.taps == [Point(120, 210)] * 3
    assert runner.paused_reason == "init did not change after 2 retries"


def test_temporary_unknown_frame_does_not_reset_change_wait():
    clock = FakeClock()
    inner = FakeInput()
    detector = StubDetector(Rect(100, 200, 40, 20))
    runner = Runner(
        screens={"advance": {"detectors": [detector], "action": {"type": "click"}}},
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        change_timeout_s=5,
    )
    image = np.zeros((960, 540, 3), np.uint8)
    runner.process(Frame(image, 0, 1))
    detector.active = False
    clock.value = 1.1
    runner.process(Frame(image, 1.1, 2))
    detector.active = True
    clock.value = 1.2
    runner.process(Frame(image, 1.2, 3))
    assert len(inner.taps) == 1


def test_router_uses_known_initial_screen_before_scanning_unrelated_screens():
    clock = FakeClock()
    initial = StubDetector(Rect(100, 200, 40, 20))
    unrelated = StubDetector(Rect(200, 300, 40, 20), False)
    runner = Runner(
        screens={
            "init": {"detectors": [initial], "action": {"type": "click"}, "next": ["advance"]},
            "advance": {"detectors": [unrelated], "action": {"type": "click"}},
        },
        interrupts=[],
        input_control=GatedInput(FakeInput(), ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    runner.process(Frame(np.zeros((960, 540, 3), np.uint8), 0, 1))
    assert initial.calls == 1
    assert unrelated.calls == 0


def test_returning_to_start_after_progress_ends_session_without_clicking_start():
    clock = FakeClock()
    inner = FakeInput()
    initial = StubDetector(Rect(100, 200, 40, 20))
    advance = StubDetector(Rect(200, 300, 40, 20), False)
    runner = Runner(
        screens={
            "init": {"detectors": [initial], "action": {"type": "click"}, "next": ["advance"]},
            "advance": {"detectors": [advance], "action": {"type": "click"}},
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    image = np.zeros((960, 540, 3), np.uint8)
    runner.process(Frame(image, 0, 1))
    initial.active = False
    advance.active = True
    clock.value = 1.1
    runner.process(Frame(image, 1.1, 2))
    initial.active = True
    advance.active = False
    clock.value = 2.2

    runner.process(Frame(image, 2.2, 3))

    assert runner.finished is True
    assert runner.finished_reason == "returned_to_start"
    assert inner.taps == [Point(120, 210), Point(220, 310)]


def test_click_jitter_stays_inside_requested_radius():
    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "init": {
                "detectors": [StubDetector(Rect(100, 200, 40, 20))],
                "action": {"type": "click", "jitter_px": 4},
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    runner.process(Frame(np.zeros((960, 540, 3), np.uint8), 0, 1))
    assert 116 <= inner.taps[0].x <= 124
    assert 206 <= inner.taps[0].y <= 214


def test_invalid_click_target_pauses_without_input():
    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "init": {
                "detectors": [StubDetector(Rect(100, 200, 40, 20))],
                "action": {"type": "click", "offset": [0, -500]},
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    runner.process(Frame(np.zeros((960, 540, 3), np.uint8), 0, 1))
    assert inner.taps == []
    assert runner.paused_reason == "click outside game frame"


def test_choice_waits_until_color_region_enters_view():
    class SlidingColor:
        calls = 0

        def classify(self, image, rect=None):
            self.calls += 1
            return (
                ColorResult(None, float("inf"), 0)
                if self.calls == 1
                else ColorResult("green", 5, 500)
            )

    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "choice": {
                "detectors": [
                    StubDetector(Rect(100, 730, 80, 20)),
                    StubDetector(Rect(330, 730, 120, 20)),
                ],
                "decide": {
                    "classifier": SlidingColor(),
                    "relative_to": 1,
                    "rect": (-30, 90, 197, 28),
                    "map": {"green": 1, "red": 0},
                },
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    image = np.zeros((960, 540, 3), np.uint8)

    runner.process(Frame(image, 0, 1))
    assert runner.paused_reason is None
    assert inner.taps == []

    clock.value = 1
    runner.process(Frame(image, 1, 2))
    assert inner.taps == [Point(390, 740)]


def test_choice_pauses_when_color_region_never_enters_view():
    class OutsideColor:
        def classify(self, image, rect=None):
            return ColorResult(None, float("inf"), 0)

    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "choice": {
                "detectors": [
                    StubDetector(Rect(100, 730, 80, 20)),
                    StubDetector(Rect(330, 730, 120, 20)),
                ],
                "decide": {
                    "classifier": OutsideColor(),
                    "relative_to": 1,
                    "rect": (-30, 90, 197, 28),
                    "map": {"green": 1, "red": 0},
                },
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
        unknown_screen_timeout_s=2,
    )
    image = np.zeros((960, 540, 3), np.uint8)
    for index, tick in enumerate((0, 1, 2.1), 1):
        clock.value = tick
        runner.process(Frame(image, tick, index))

    assert inner.taps == []
    assert runner.paused_reason == "choice color region unavailable"


def test_gated_input_prevents_simultaneous_clicks_from_two_callers():
    class SlowInput(FakeInput):
        def tap(self, point):
            time.sleep(0.02)
            super().tap(point)

    clock = FakeClock()
    inner = SlowInput()
    gated = GatedInput(inner, ClickGate(clock, jitter=(0, 0)))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _try_tap(gated), range(2)))
    assert sorted(results) == ["blocked", "clicked"]
    assert len(inner.taps) == 1


def _try_tap(gated):
    try:
        gated.tap(Point(1, 2))
        return "clicked"
    except ClickTooSoon:
        return "blocked"


def test_choice_uses_glyph_fallback_when_color_is_unknown():
    class UnknownColor:
        def classify(self, image, rect=None):
            return ColorResult(None, 60, 500)

    class Reader:
        def read(self, image):
            return "41%"

        def should_fight(self, value):
            return value == "41%"

    clock = FakeClock()
    inner = FakeInput()
    runner = Runner(
        screens={
            "choice": {
                "detectors": [
                    StubDetector(Rect(100, 600, 40, 20)),
                    StubDetector(Rect(300, 600, 40, 20)),
                ],
                "decide": {
                    "classifier": UnknownColor(),
                    "map": {"green": 1, "red": 0},
                    "fallback": {
                        "reader": Reader(),
                        "relative_to": 1,
                        "rect": [0, 90, 80, 30],
                        "fight": 1,
                        "retreat": 0,
                    },
                },
            }
        },
        interrupts=[],
        input_control=GatedInput(inner, ClickGate(clock, jitter=(0, 0))),
        clock=clock,
    )
    runner.process(Frame(np.zeros((960, 540, 3), np.uint8), 0, 1))
    assert inner.taps == [Point(320, 610)]
