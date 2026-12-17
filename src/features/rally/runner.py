from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from threading import Event
from typing import Literal

from gametool.core import Frame, FrameSource, InputController, Point
from gametool.desktop.adapters import AdbDeviceOffline
from gametool.features.rally.vision import (
    RallyNavigation,
    RallyOutcome,
    RallyPopup,
    RallyScreen,
    RallyTarget,
    RallyVision,
    same_rally_anchor,
)

JOIN_TIMEOUT_S = 2.5
JOIN_RETRY_S = 1.0
NAV_RETRY_S = 2.5
POPUP_CLEAR_S = 0.25
OPEN_CHAT_RETRY_S = 3.0
UNKNOWN_TIMEOUT_S = 15.0
CHAT_REVISIT_S = 90.0
LIST_LOAD_S = 1.5
SCROLL_SETTLE_S = 0.25
ADB_RETRY_DELAY_S = 0.5


class RallyObservationChanged(RuntimeError):
    """The input route no longer matches the observed frame."""


@dataclass
class RallyProgress:
    joined: int = 0
    last_join_at: datetime | None = None


@dataclass(frozen=True)
class RallyEvent:
    kind: Literal["state", "joined", "skipped", "unconfirmed", "join_failed", "paused", "stopped"]
    message: str
    joined: int
    last_join_at: datetime | None


@dataclass
class Navigation:
    action: RallyNavigation | Literal["open_card"]
    screen: RallyScreen
    sent_at: float
    attempts: int = 1
    target: RallyTarget | None = None


@dataclass
class Popup:
    kind: RallyPopup
    sent_at: float
    attempts: int = 0
    clear_since: float | None = None


@dataclass
class Join:
    screen: RallyScreen
    target: RallyTarget
    sent_at: float
    attempts: int = 1
    joined_observations: int = 0


@dataclass
class Scroll:
    before: bytes
    sent_at: float
    observed: bytes | None = None
    observed_at: float = 0
    moved: bool = False


class RallyRunner:
    def __init__(
        self,
        source: FrameSource,
        controller: InputController,
        vision: RallyVision,
        *,
        stop: Event,
        emit: Callable[[RallyEvent], None],
        monotonic: Callable[[], float] = time.monotonic,
        wall_time: Callable[[], datetime] = lambda: datetime.now().astimezone(),
        on_adb_retry: Callable[[AdbDeviceOffline, int], None] | None = None,
        on_frame: Callable[[Frame, float], None] | None = None,
        progress: RallyProgress | None = None,
    ):
        self.source, self.controller, self.vision = source, controller, vision
        self.stop, self.emit = stop, emit
        self.on_adb_retry = on_adb_retry
        self.on_frame = on_frame
        self.monotonic, self.wall_time = monotonic, wall_time
        self.progress = progress if progress is not None else RallyProgress()
        self.last_index = -1
        self.sent_at = float("-inf")
        self.last_known_at = monotonic()
        self.screen: RallyScreen = "unknown"
        self.entered = False
        self.observed: RallyScreen = "unknown"
        self.observations = 0
        self.navigation: Navigation | None = None
        self.popup: Popup | None = None
        self.pending_join: Join | None = None
        self.chat_target: RallyTarget | None = None
        self.chat_seen: list[tuple[RallyTarget, float]] = []
        self.chat_unconfirmed: list[RallyTarget] = []
        self.list_unconfirmed: list[RallyTarget] = []
        self.handled: list[RallyTarget] = []
        self.detail_processed = False
        self.empty_since: float | None = None
        self.scroll: Scroll | None = None
        self.swipes = 0
        self.scroll_recheck = False
        self.list_done = False
        self.finished = False

    def _emit(
        self, kind: Literal["state", "joined", "skipped", "unconfirmed", "join_failed", "paused", "stopped"],
        message: str,
    ) -> None:
        self.emit(RallyEvent(kind, message, self.progress.joined, self.progress.last_join_at))

    def _pause(self, message: str) -> None:
        self.finished = True
        self._emit("paused", message)

    def run(self) -> None:
        offline_attempts = 0
        while not self.stop.is_set() and not self.finished:
            try:
                capture_started_at = self.monotonic()
                frame = self.source.latest()
                previous_index = self.last_index
                if self.on_frame is not None and frame is not None and frame.index > previous_index:
                    self.on_frame(frame, (self.monotonic() - capture_started_at) * 1000)
                self.step(frame)
            except AdbDeviceOffline as error:
                if offline_attempts >= 3:
                    raise
                offline_attempts += 1
                if self.on_adb_retry is not None:
                    self.on_adb_retry(error, offline_attempts)
                self.stop.wait(ADB_RETRY_DELAY_S)
                continue
            if self.last_index != previous_index:
                offline_attempts = 0
            if frame is None or self.last_index == previous_index:
                self.stop.wait(0.02)
        if self.stop.is_set():
            self._emit("stopped", "Đã dừng")

    def _tap(self, point: Point) -> bool:
        if self.stop.is_set():
            return False
        try:
            self.controller.tap(point)
        except RallyObservationChanged:
            return False
        self.sent_at = self.monotonic()
        return True

    def _start_navigation(
        self, action: RallyNavigation | Literal["open_card"], point: Point,
        target: RallyTarget | None = None,
    ) -> None:
        if not self._tap(point):
            return
        self.navigation = Navigation(action, self.screen, self.sent_at, target=target)
        if action == "open_card":
            self.chat_target = target
        self._emit("state", {
            "open_card": "Đang mở Tổng Tấn Công",
            "open_chat": "Đang mở chat Liên Minh",
            "back": "Đang quay lại bản đồ",
            "close_list": "Đang đóng danh sách",
        }[action])

    def _handle_popup(self, frame: Frame) -> bool:
        detected = self.vision.popup(frame)
        popup = self.popup
        now = self.monotonic()
        # A missed label during the close animation must not rearm Confirm.
        if detected is None or (popup and popup.kind == "map_tile" and detected[0] == "confirm"):
            if popup is None:
                return False
            if popup.clear_since is None:
                popup.clear_since = frame.timestamp
            if frame.timestamp - popup.clear_since < POPUP_CLEAR_S:
                return True
            self.popup = None
            self.observed, self.observations = "unknown", 0
            if self.navigation:
                self.navigation.sent_at = now
            if self.pending_join:
                self.pending_join.sent_at = now
                self.pending_join.joined_observations = 0
            return detected is not None

        kind, point = detected
        self.last_known_at = now
        if popup is None or popup.kind != kind:
            popup = self.popup = Popup(kind, now)
        popup.clear_since = None
        elapsed = now - popup.sent_at
        retry_due = elapsed >= NAV_RETRY_S
        if (retry_due and popup.attempts >= 3) or (point is None and elapsed >= UNKNOWN_TIMEOUT_S):
            self._pause(
                "Không đóng được popup Xác nhận" if kind == "confirm"
                else "Không đóng được popup ô đất"
            )
        elif point is not None and (popup.attempts == 0 or retry_due) and self._tap(point):
            if popup.attempts == 0:
                self._emit("state", "Đang xác nhận popup" if kind == "confirm" else "Đang đóng popup ô đất")
            popup.attempts += 1
            popup.sent_at = self.sent_at
        return True

    def _observe(self, frame: Frame) -> RallyScreen:
        idle_chat = self.screen == "chat" and self.navigation is None and self.pending_join is None
        observed: RallyScreen = "chat" if idle_chat and self.vision.chat_ready(frame) else (
            self.vision.screen(frame)
        )
        if observed == self.observed:
            self.observations += 1
        else:
            self.observed, self.observations = observed, 1
        if observed != "unknown" and (self.entered or observed in ("map", "chat")):
            self.last_known_at = self.monotonic()
        return observed

    def _change_screen(self, observed: RallyScreen) -> None:
        if observed == self.screen:
            return
        self.screen = observed
        self.empty_since = None
        if observed == "list":
            self.swipes, self.list_done, self.scroll_recheck = 0, False, False
            self.handled.clear()
            self.scroll = None
        if observed == "detail":
            self.detail_processed = False
        self._emit("state", {
            "chat": "Đang chờ Tổng Tấn Công trong chat",
            "detail": "Đang xem chi tiết Tổng Tấn Công",
            "list": "Đang quét danh sách Tổng Tấn Công",
            "map": "Đang ở bản đồ Săn Vàng",
            "unknown": "Đang nhận diện màn hình",
        }[observed])

    def _handle_navigation(self, frame: Frame, observed: RallyScreen) -> bool:
        nav = self.navigation
        if nav is None:
            return False
        arrived = {
            "open_card": ("detail", "list"),
            "open_chat": ("chat",),
            "back": ("map", "chat"),
            "close_list": ("map", "chat"),
        }[nav.action]
        if observed in arrived and self.observations >= 2:
            if nav.action == "open_card" and nav.target:
                self.chat_seen.append((nav.target, self.monotonic() + CHAT_REVISIT_S))
            self.navigation = None
            self._change_screen(observed)
            return False
        timeout = OPEN_CHAT_RETRY_S if nav.action == "open_chat" else NAV_RETRY_S
        if self.monotonic() - nav.sent_at < timeout:
            return True
        if observed != nav.screen:
            # Map can flash briefly during card navigation.
            if self.monotonic() - nav.sent_at >= UNKNOWN_TIMEOUT_S:
                self._pause("Màn hình không phản hồi sau thao tác điều hướng")
            return True
        if self.observations < 2:
            return True
        point = None
        if nav.action == "open_card" and nav.target:
            target = next((
                candidate for candidate in self.vision.joins(frame, "chat")
                if not candidate.full and same_rally_anchor(candidate.anchor, nav.target.anchor)
            ), None)
            if target is None:
                self.navigation, self.chat_target = None, None
                return False
            point = target.point
        elif nav.action in ("back", "close_list", "open_chat"):
            point = self.vision.nav_point(frame, nav.action)
        if nav.attempts >= 3 or (point is None and self.monotonic() - nav.sent_at >= UNKNOWN_TIMEOUT_S):
            self._pause(
                "Không mở được chat Liên Minh" if nav.action == "open_chat"
                else "Không chuyển được màn hình Tổng Tấn Công"
            )
        elif point is not None and self._tap(point):
            nav.attempts += 1
            nav.sent_at = self.sent_at
            self._emit("state", f"Thử điều hướng lần {nav.attempts}")
        return True

    def _handle_join(self, frame: Frame, observed: RallyScreen) -> bool:
        join = self.pending_join
        if join is None:
            return False
        outcome: RallyOutcome = "unknown"
        returned_to_chat = observed == "chat" and self.observations >= 2
        if observed == join.screen and self.observations >= 2:
            outcome = self.vision.result(frame, join.screen, join.target)
        elif (
            returned_to_chat
            and join.screen == "detail"
            and self.chat_target is not None
            and self.vision.result(frame, "chat", self.chat_target) == "joined"
        ):
            outcome = "joined"
        join.joined_observations = join.joined_observations + 1 if outcome == "joined" else 0
        if outcome == "joined" and join.joined_observations < 2:
            return True
        elapsed = self.monotonic() - join.sent_at
        if outcome == "still_available":
            if frame.timestamp - join.sent_at < JOIN_RETRY_S:
                return True
            if join.attempts <= 5:
                candidate = self.vision.matching_join(frame, join.screen, join.target)
                if candidate is not None and not candidate.full and self._tap(candidate.point):
                    join.attempts += 1
                    join.target = candidate
                    join.sent_at = self.sent_at
                    self._emit("state", f"Đang thử lại nút Tham gia lần {join.attempts - 1}/5")
                    return True
            if elapsed < JOIN_TIMEOUT_S:
                return True
        elif outcome == "unknown" and elapsed < JOIN_TIMEOUT_S:
            return True
        self.pending_join = None
        if outcome == "joined":
            self.progress.joined += 1
            self.progress.last_join_at = self.wall_time()
            self._emit("joined", "Game đã xác nhận lượt bấm Tham gia")
        elif outcome == "unavailable":
            candidate = self.vision.matching_join(frame, join.screen, join.target)
            self._remember_failed_join(join, candidate.slots if candidate and candidate.full else None)
            self._emit("skipped", "Rally không còn chỗ")
        else:
            self._remember_failed_join(join)
            if join.attempts > 5:
                self._emit("join_failed", "Lỗi: Không xác nhận được lượt Tham gia sau 5 lần thử lại")
            elif returned_to_chat:
                self._emit("unconfirmed", "Chưa xác nhận được lượt Tham gia: game đã quay lại chat Liên Minh")
            else:
                self._emit("unconfirmed", "Chưa xác nhận được lượt Tham gia: hết thời gian chờ phản hồi của game")
        self.empty_since = None
        return False

    def _remember_failed_join(self, join: Join, slots: tuple[int, int] | None = None) -> None:
        if self.chat_target and join.screen == "detail":
            self.chat_unconfirmed.append(
                replace(self.chat_target, slots=slots) if slots else self.chat_target
            )
        elif join.screen == "list":
            self.list_unconfirmed.append(replace(join.target, slots=slots) if slots else join.target)

    def _handle_scroll(self, frame: Frame) -> bool:
        scroll = self.scroll
        if scroll is None:
            return False
        now = self.monotonic()
        signature = self.vision.list_signature(frame)
        moved = not same_rally_anchor(signature, scroll.before)
        scroll.moved |= moved
        if scroll.observed is None or not same_rally_anchor(signature, scroll.observed):
            scroll.observed, scroll.observed_at = signature, now
        if now - scroll.observed_at >= SCROLL_SETTLE_S and scroll.moved:
            self.scroll = None
            self.scroll_recheck = False
            self.list_done = not moved
            self.empty_since = now
            return False
        if now - scroll.sent_at >= NAV_RETRY_S:
            self.scroll = None
            if moved and now - scroll.observed_at < SCROLL_SETTLE_S:
                self._pause("Danh sách Tổng Tấn Công chưa ổn định sau khi cuộn")
                return True
            if self.scroll_recheck or self.swipes >= 8:
                self.list_done = True
                self._emit("state", "Chưa xác nhận cuộn thêm danh sách")
            self.scroll_recheck = True
            self.empty_since = now - LIST_LOAD_S
            return False
        return True

    def _chat(self, frame: Frame) -> None:
        now = self.monotonic()
        self.chat_seen = [(target, until) for target, until in self.chat_seen if until > now]
        for target in self.vision.joins(frame, "chat"):
            if target.full:
                continue
            if any(self._same_unchanged_target(target, old) for old, _ in self.chat_seen):
                continue
            if any(self._same_unchanged_target(target, old) for old in self.chat_unconfirmed):
                continue
            self._start_navigation("open_card", target.point, target)
            return

    @staticmethod
    def _same_unchanged_target(target: RallyTarget, old: RallyTarget) -> bool:
        return same_rally_anchor(target.anchor, old.anchor) and (
            target.slots is None or old.slots is None or (
                target.slots[1] == old.slots[1] and target.slots[0] >= old.slots[0]
            )
        )

    def _rallies(self, frame: Frame, screen: Literal["detail", "list"]) -> None:
        now = self.monotonic()
        if screen == "list" and self._handle_scroll(frame):
            return
        if screen == "list" or not self.detail_processed:
            targets = self.vision.joins(frame, screen)
            for target in targets:
                if target.full or (screen == "list" and any(
                    same_rally_anchor(target.anchor, old.anchor) for old in self.handled
                )) or (screen == "list" and any(
                    self._same_unchanged_target(target, old) for old in self.list_unconfirmed
                )):
                    continue
                if self._tap(target.point):
                    self.pending_join = Join(screen, target, self.sent_at)
                    self.handled.append(target)
                    self.detail_processed = screen == "detail"
                    self._emit("state", "Đang chờ game xác nhận lượt bấm Tham gia")
                return
            if self.empty_since is None:
                self.empty_since = now
            if targets and screen == "detail":
                if self.chat_target:
                    full = next((target.slots for target in targets if target.full), None)
                    if full:
                        self.chat_unconfirmed.append(replace(self.chat_target, slots=full))
                self.detail_processed = True
            elif now - self.empty_since < LIST_LOAD_S:
                return
        if screen == "list" and not self.list_done and self.swipes < 8:
            if self.stop.is_set():
                return
            signature = self.vision.list_signature(frame)
            try:
                self.controller.swipe(Point(520, 750), Point(520, 312), 450)
            except RallyObservationChanged:
                return
            self.sent_at = self.monotonic()
            self.scroll = Scroll(signature, self.sent_at)
            self.swipes += 1
            self._emit("state", f"Đang cuộn danh sách · {self.swipes}/8")
        else:
            action: RallyNavigation = "back" if screen == "detail" else "close_list"
            point = self.vision.nav_point(frame, action)
            if point is not None:
                self._start_navigation(action, point)
            elif self.empty_since is not None and now - self.empty_since >= UNKNOWN_TIMEOUT_S:
                self._pause("Không tìm thấy nút đóng Tổng Tấn Công")

    def step(self, frame: Frame | None) -> None:
        if self.finished or self.stop.is_set():
            return
        fresh = frame is not None and frame.index > self.last_index and frame.timestamp > self.sent_at
        if frame is not None and fresh:
            self.last_index = frame.index
            if self._handle_popup(frame):
                return
        if self.monotonic() - self.last_known_at >= UNKNOWN_TIMEOUT_S:
            self._pause("Không nhận diện được màn hình Tổng Tấn Công")
            return
        if frame is None or not fresh:
            return
        observed = self._observe(frame)
        if not self.entered:
            if observed not in ("map", "chat") or self.observations < 2:
                return
            self.entered = True
        if self._handle_navigation(frame, observed) or self._handle_join(frame, observed):
            return
        if observed == "unknown" or self.observations < 2:
            return
        self._change_screen(observed)
        if observed == "chat":
            self._chat(frame)
        elif observed == "map":
            point = self.vision.nav_point(frame, "open_chat")
            if point is not None:
                self._start_navigation("open_chat", point)
            elif self.empty_since is None:
                self.empty_since = self.monotonic()
            elif self.monotonic() - self.empty_since >= UNKNOWN_TIMEOUT_S:
                self._pause("Không tìm thấy nút mở chat Liên Minh")
        elif observed in ("detail", "list"):
            self._rallies(frame, observed)
