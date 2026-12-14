from threading import Event
from types import SimpleNamespace
from typing import cast

import numpy as np
from gametool.core import Frame, Point, Rect
from gametool.features.rally.runner import RallyEvent, RallyObservationChanged, RallyRunner
from gametool.features.rally.vision import RallyTarget, RallyVision


class Harness:
    def __init__(self):
        self.now = 0.0
        self.index = 0
        self.scene = "map"
        self.confirm = None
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
            nav_point=lambda _frame, action: self.map_button if action == "open_chat" else Point(30, 900),
            confirm_point=lambda _: self.confirm,
            list_signature=lambda _: self.signature,
        )
        self.runner = RallyRunner(
            SimpleNamespace(), self, cast(RallyVision, self.vision),
            stop=self.stop, emit=self.events.append, monotonic=lambda: self.now,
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
    assert h.runner.joined == 0
    h.frame(0.3, "map")
    h.frame(0.4, "detail")
    h.frame(0.5)
    assert h.events[-1].joined == 1
    assert h.events[-1].last_join_at is not None
    h.outcome = "joined"
    h.frame(0.8, captured_at=0.4)
    assert h.runner.pending_join is not None
    h.frame(0.9)
    h.frame(1.0, "map")
    h.frame(1.1)
    assert h.runner.joined == 1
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
    assert h.runner.joined == 1
    assert [p for _, p in h.taps].count(button.point) == 2
    assert sum(e.kind == "unconfirmed" for e in h.events) == 1


def test_rejected_join_tap_only_counts_after_successful_retry():
    h = Harness()
    button = target(300, 30)
    h.targets = (button,)
    h.frame(0, "chat")
    h.frame(0.1)
    h.frame(0.3, "detail")
    h.reject = True
    h.frame(0.4)
    assert h.runner.joined == 0
    assert h.runner.last_join_at is None
    h.reject = False
    h.frame(0.5)
    assert h.events[-1].joined == 1
    assert h.taps == [(0.1, button.point), (0.5, button.point)]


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
    assert h.runner.entered
    assert not h.runner.finished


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
