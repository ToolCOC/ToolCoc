from threading import Event
from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest
from gametool.core import Frame, Point, Rect
from gametool.features.rally.runner import (
    RallyEvent,
    RallyObservationChanged,
    RallyProgress,
    RallyRunner,
)
from gametool.features.rally.vision import RallyTarget, RallyVision


class Harness:
    def __init__(self, progress=None):
        self.now = 0.0
        self.index = 0
        self.scene = "map"
        self.confirm = None
        self.map_tile = None
        self.targets = ()
        self.outcome = "unknown"
        self.signature = b"before"
        self.taps: list[tuple[float, Point]] = []
        self.swipes = []
        self.events: list[RallyEvent] = []
        self.stop = Event()
        self.map_button = Point(500, 755)
        self.reject = False
        self.vision = SimpleNamespace(
            chat_ready=lambda _: self.scene == "chat",
            screen=lambda _: self.scene,
            joins=lambda _frame, _scene: self.targets,
            result=lambda _frame, _scene, _target: self.outcome,
            matching_join=lambda frame, scene, target: RallyVision.matching_join(
                self.vision, frame, scene, target,
            ),
            nav_point=lambda _frame, action: self.map_button if action == "open_chat" else Point(30, 900),
            popup=lambda _: self.map_tile or (("confirm", self.confirm) if self.confirm else None),
            list_signature=lambda _: self.signature,
        )
        self.runner = RallyRunner(
            SimpleNamespace(), self, cast(RallyVision, self.vision),
            stop=self.stop, emit=self.events.append, monotonic=lambda: self.now, progress=progress,
        )

    def tap(self, point):
        if self.reject:
            raise RallyObservationChanged()
        self.taps.append((self.now, point))

    def swipe(self, *args):
        self.swipes.append(args)

    def frame(self, at, scene=None, captured_at=None):
        self.now = at
        self.index += 1
        if scene is not None:
            self.scene = scene
        self.runner.step(Frame(np.empty((0, 0, 3)), at if captured_at is None else captured_at, self.index))


def target(y, anchor, slots=None):
    return RallyTarget(Rect(200, y, 80, 24), bytes([anchor] * 240), slots)


def test_start_on_map_waits_three_seconds_and_retries_at_most_twice():
    h = Harness()
    h.frame(0)
    h.frame(0.1)
    h.frame(3.0)
    h.map_button = Point(498, 750)
    h.frame(3.11)
    h.frame(6.12)
    h.frame(9.13)
    assert h.taps == [
        (0.1, Point(500, 755)), (3.11, Point(498, 750)), (6.12, Point(498, 750)),
    ]
    assert h.events[-1].message == "Không mở được chat Liên Minh"


def test_delayed_chat_cancels_retry_and_opening_from_chat_skips_map_button():
    h = Harness()
    h.frame(0)
    h.frame(0.1)
    h.frame(2.9, "chat")
    h.frame(3.2)
    assert len(h.taps) == 1
    h = Harness()
    h.frame(0, "chat")
    h.frame(0.1)
    assert h.taps == []


def test_start_does_not_act_on_a_back_button_before_san_vang_or_chat_is_seen():
    h = Harness()
    h.targets = (target(880, 90),)
    for at in (0, 1, 3, 15):
        h.frame(at, "detail")
    assert h.taps == []
    assert h.events[-1].kind == "paused"


def test_full_green_rally_is_skipped_without_blocking_other_candidates():
    h = Harness()
    filled = target(300, 30, (12, 12))
    available = target(500, 90, (29, 30))
    h.targets = (filled, available)
    h.frame(0, "chat")
    h.frame(0.1)
    assert h.taps == [(0.1, available.point)]


def test_join_uses_post_tap_frame_counts_once_and_returns_via_the_map():
    h = Harness()
    button = target(300, 30)
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    assert h.runner.progress.joined == 0
    h.frame(0.3, "map")
    h.frame(0.4, "detail")
    h.frame(0.5)
    assert h.events[-1].joined == 0
    assert h.events[-1].last_join_at is None
    h.outcome = "joined"
    h.frame(0.8, captured_at=0.4)
    assert h.runner.pending_join is not None
    h.frame(0.9)
    assert h.runner.progress.joined == 0
    h.frame(0.95)
    h.frame(1.0, "map")
    h.frame(1.1)
    assert h.runner.progress.joined == 1
    assert [p for _, p in h.taps] == [button.point, button.point, Point(30, 900), h.map_button]


def test_unconfirmed_join_does_not_retry_when_unchanged_chat_button_remains():
    h = Harness()
    button = target(300, 30, (1, 4))
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, "detail")
    h.frame(0.4)
    h.frame(3.0)
    h.frame(3.1, "chat")
    h.frame(3.2)
    for at in range(4, 97):
        h.frame(at)
    assert h.runner.progress.joined == 0
    assert [p for _, p in h.taps].count(button.point) == 2
    assert sum(e.kind == "unconfirmed" for e in h.events) == 1


@pytest.mark.parametrize("screen", ["detail", "list"])
def test_join_waits_without_navigating_and_logs_an_unexpected_return_to_chat(screen):
    h = Harness()
    card = target(300, 30, (1, 4))
    h.targets = (card,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, screen)
    h.frame(0.4)
    h.targets = ()
    h.frame(0.5)
    h.frame(0.6)
    assert h.taps == [(0.1, card.point), (0.4, card.point)]
    assert not h.swipes

    h.targets = (card,)
    h.frame(0.7, "chat")
    h.frame(0.8)
    h.frame(3.0)
    failure = next(event for event in h.events if event.kind == "unconfirmed")
    assert "chat" in failure.message
    assert h.runner.progress.joined == 0
    assert len(h.taps) == 2


def test_detail_join_confirms_the_original_card_if_game_returns_to_chat():
    h = Harness()
    card = target(300, 30)
    h.targets = (card,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.targets = (target(875, 90),)
    h.frame(0.3, "detail")
    h.frame(0.4)
    h.vision.result = lambda _, screen, rally: (
        "joined" if screen == "chat" and rally == card else "unknown"
    )
    h.targets = ()
    h.frame(0.5, "chat")
    h.frame(0.6)
    assert h.runner.progress.joined == 0
    h.frame(0.7)
    assert h.runner.progress.joined == 1
    assert len(h.taps) == 2


def test_rejected_join_tap_only_counts_after_successful_retry():
    h = Harness()
    button = target(300, 30)
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, "detail")
    h.reject = True
    h.frame(0.4)
    assert h.runner.progress.joined == 0
    assert h.runner.progress.last_join_at is None
    h.reject = False
    h.frame(0.5)
    assert h.events[-1].joined == 0
    assert h.taps == [(0.1, button.point), (0.5, button.point)]
    h.outcome = "joined"
    h.frame(0.6)
    h.frame(0.7)
    assert h.events[-1].joined == 1


def test_join_count_accumulates_across_workers_in_the_same_runtime():
    progress = RallyProgress()
    for prior_count in (0, 1):
        h = Harness(progress)
        h.targets = (target(300, 30),)
        h.frame(0, "chat")
        h.frame(0.1)
        assert h.events[-1].joined == prior_count
        assert h.events[-1].last_join_at == progress.last_join_at
        h.frame(0.3, "detail")
        h.frame(0.4)
        h.outcome = "joined"
        h.frame(0.5)
        h.frame(0.6)
        assert h.events[-1].joined == prior_count + 1
        assert h.events[-1].last_join_at is not None
    assert Harness().runner.progress.joined == 0


@pytest.mark.parametrize(("screen", "retry_result"), [
    ("detail", "joined"), ("detail", "unavailable"),
])
def test_visible_join_retries_after_one_second_without_counting_until_game_confirms(screen, retry_result):
    h = Harness()
    button = target(300, 30, (1, 4))
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, screen)
    h.frame(0.4)
    h.outcome = "still_available"
    h.frame(1.3)
    h.frame(1.5, captured_at=1.35)
    assert len(h.taps) == 2
    assert h.runner.progress.joined == 0
    h.frame(1.51)
    assert h.taps == [(0.1, button.point), (0.4, button.point), (1.51, button.point)]
    assert h.runner.pending_join is not None
    assert h.runner.progress.joined == 0

    h.outcome = retry_result
    h.frame(1.6, captured_at=1.5)
    assert h.runner.progress.joined == 0
    h.frame(1.7)
    assert h.runner.progress.joined == 0
    h.frame(1.8)
    assert h.runner.pending_join is None
    assert [p for _, p in h.taps].count(button.point) == 3
    assert h.runner.progress.joined == (1 if retry_result == "joined" else 0)


@pytest.mark.parametrize("final_outcome", ["joined", "still_available", "unknown"])
def test_join_never_bumps_count_or_exceeds_five_retries_without_confirmation(final_outcome):
    h = Harness()
    button = target(300, 30, (1, 4))
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, "list")
    h.frame(0.4)
    h.outcome = "still_available"
    for moment in (2, 3, 4, 5, 6):
        h.frame(moment)
    assert h.runner.progress.joined == 0
    assert h.runner.pending_join is not None
    assert [at for at, point in h.taps[1:] if point == button.point] == [0.4, 2, 3, 4, 5, 6]

    h.outcome = final_outcome
    h.frame(7)
    assert h.runner.progress.joined == 0
    assert h.runner.pending_join is not None
    assert len(h.taps) == 7
    h.frame(9)
    assert h.runner.pending_join is None
    assert [p for _, p in h.taps].count(button.point) == 7  # Includes opening the chat card.
    assert h.runner.progress.joined == (1 if final_outcome == "joined" else 0)
    assert sum(event.kind == "join_failed" for event in h.events) == (final_outcome != "joined")


def test_full_detail_does_not_reopen_unknown_chat_card_until_observed_slot_opens():
    h = Harness()
    card = target(300, 30)
    h.targets = (card,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.targets = (target(875, 90, (8, 8)),)
    h.frame(0.3, "detail")
    h.frame(0.4)
    h.targets = (card,)
    h.frame(0.5, "chat")
    h.frame(0.6)
    for moment in range(1, 94):
        h.frame(moment)
    assert h.taps == [(0.1, card.point), (0.4, Point(30, 900))]
    h.targets = (target(300, 30, (7, 8)),)
    h.frame(94)
    assert h.taps[-1] == (94, card.point)


def test_unknown_popup_gets_priority_and_persistent_button_stops():
    h = Harness()
    h.confirm = Point(270, 610)
    for at in (0, 1, 2.6, 5.2, 7.8):
        h.frame(at, "unknown")
    assert [p for _, p in h.taps] == [h.confirm] * 3
    assert h.events[-1].kind == "paused"


def test_fresh_confirm_popup_is_processed_when_screen_timeout_expires():
    h = Harness()
    h.frame(0, "unknown")
    h.confirm = Point(270, 606)
    h.frame(15)
    assert h.taps == [(15, h.confirm)]
    assert h.events[-1].message == "Đang xác nhận popup"
    h.confirm = None
    h.frame(15.1, "chat")
    h.frame(15.2)
    h.frame(15.4)
    h.frame(15.5)
    assert h.runner.entered
    assert not h.runner.finished


def test_confirm_retries_on_a_visible_button_after_a_short_detection_gap():
    h = Harness()
    button = Point(270, 606)
    h.confirm = button
    h.frame(0, "unknown")
    h.confirm = None
    h.frame(0.1)
    h.frame(0.2)
    h.confirm = button
    h.frame(0.3)
    h.frame(2.49)
    h.frame(2.5)
    assert h.taps == [(0, button), (2.5, button)]


def test_map_tile_takes_priority_after_confirm_and_releases_map_when_clear():
    h = Harness()
    confirm, close = Point(270, 606), Point(270, 930)
    h.confirm = confirm
    h.frame(0, "unknown")
    h.map_tile = ("map_tile", None)
    h.frame(0.1, "map")
    h.map_tile = ("map_tile", close)
    h.frame(0.2, captured_at=0)
    h.frame(0.3)
    h.map_tile = None
    h.frame(0.4)
    h.map_tile = ("map_tile", close)
    h.frame(0.5)
    assert h.taps == [(0, confirm), (0.3, close)]

    h.map_tile = h.confirm = None
    h.frame(0.6)
    h.frame(0.8)
    h.frame(0.9)
    h.frame(1.0)
    assert h.taps[-1] == (1.0, h.map_button)


def test_map_tile_without_close_button_blocks_navigation_and_pauses():
    h = Harness()
    h.map_tile = ("map_tile", None)
    for at in (0, 0.5, 2.5, 15):
        h.frame(at)
    assert h.taps == []
    assert h.events[-1].message == "Không đóng được popup ô đất"


def test_closing_map_tile_preserves_pending_join_until_the_result_returns():
    h = Harness()
    button = target(885, 30)
    h.runner.entered = True
    h.targets = (button,)
    h.frame(0, "detail")
    h.frame(0.1)
    h.map_tile = ("map_tile", Point(270, 930))
    h.frame(1, "unknown")
    h.frame(3)
    h.map_tile = None
    h.outcome = "joined"
    h.frame(3.2, "detail")
    h.frame(3.5)
    h.frame(3.6)
    assert h.runner.pending_join is not None
    h.frame(3.7)
    assert h.runner.progress.joined == 1
    assert h.taps == [(0.1, button.point), (1, Point(270, 930)), (3.7, Point(30, 900))]


def test_rejected_route_does_not_start_pending_action_and_stop_blocks_input():
    h = Harness()
    h.reject = True
    h.frame(0)
    h.frame(0.1)
    assert h.runner.navigation is None
    h.reject = False
    h.stop.set()
    h.frame(0.2)
    assert h.taps == []


def test_eighth_swipe_revealed_rally_is_processed_before_leaving():
    h = Harness()
    h.runner.entered = True
    h.frame(0, "list")
    h.frame(0.1)
    h.frame(1.7)
    assert len(h.swipes) == 1
    h.runner.swipes = 8
    h.signature = b"after!"
    h.targets = (target(500, 80),)
    h.frame(1.9)
    h.frame(2.2)
    assert h.taps == [(2.2, h.targets[0].point)]
    assert len(h.swipes) == 1
