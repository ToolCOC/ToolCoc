from __future__ import annotations

from typing import Literal

import numpy as np

from gametool.core import Frame, Match, Rect
from gametool.cozy_farm_vision import GrowthPanelReader
from gametool.engine import Runner
from gametool.glyph import UnknownGlyph
from gametool.house import HouseDetector, HouseScanRunner


class CozyFarmGrowthRunner(HouseScanRunner):
    def __init__(
        self,
        base: Runner,
        arrival: HouseDetector,
        target: HouseDetector,
        panel: GrowthPanelReader,
        min_growth_percent: int,
        supported: HouseDetector,
        close_button: HouseDetector,
        uids: tuple[str, ...],
    ):
        super().__init__(base, arrival, target, entry_screen="profile_support")
        self.panel = panel
        self.min_growth_percent = min_growth_percent
        self.supported = supported
        self.close_button = close_button
        self.uids = uids
        self.current_uid_index = 0
        self.growth_phase: Literal[
            "house",
            "await_panel",
            "await_support_confirmation",
            "await_close",
            "exit_house",
            "await_support_list",
        ] = "house"
        self.growth_since = 0.0
        self.seen_names: list[np.ndarray] = []
        self.pending_name: np.ndarray | None = None

    def _on_scan_exhausted(self, frame: Frame) -> None:
        self.growth_phase = "exit_house"
        self.growth_since = self.clock.now()
        self.events.append(
            {"event": "house_scan_complete", "uid": self.uids[self.current_uid_index]}
        )

    def _prepare_next_uid(self) -> None:
        self.current_uid_index += 1
        self.text_value = self.uids[self.current_uid_index]
        self.phase = "search"
        self.growth_phase = "house"
        self.last_clicked_screen = "init"
        self.preferred_screen = "support_search"
        self.waiting_screen = None
        self.wait_since = 0.0
        self.retry_count = 0
        self.unknown_since = None
        self.unready_color_since = None
        self.finished = False
        self.finished_reason = None
        self.house_wait_since = None
        self.zoom_before = None
        self.zoom_attempts = 0
        self.zoom_changed = False
        self.zoom_stable = 0
        self.zoom_unreadable = 0
        self.pan_direction = "left"
        self.pan_before = None
        self.pan_attempts = 0
        self.pan_stable = 0
        self.pan_unreadable = 0
        self.ignored_targets.clear()
        self.last_target_point = None
        self.seen_names.clear()
        self.pending_name = None

    def process(self, frame: Frame) -> None:
        if self.paused_reason or self.finished or frame.index == self.last_index:
            return
        if self.growth_phase == "house":
            super().process(frame)
            if self.finished and self.finished_reason == "house_target_selected":
                self.finished = False
                self.growth_phase = "await_panel"
                self.growth_since = self.clock.now()
            return
        if self.paused_reason or self.finished or frame.index == self.last_index:
            return
        self.last_index = frame.index
        now = self.clock.now()
        if self.growth_phase == "exit_house":
            close = self.close_button.detect(frame)
            if close is not None:
                if not self.input.gate.ready() or not self._act({"type": "click"}, close, frame):
                    return
                self.growth_phase = "await_support_list"
                self.growth_since = now
                self.events.append({"event": "house_closed", "at": now})
            elif now - self.growth_since >= self.unknown_screen_timeout_s:
                self._pause("house close button not found", frame)
            return
        if self.growth_phase == "await_support_list":
            search = self.screens["support_search"]["detectors"][0].detect(frame)
            if search is not None:
                if self.current_uid_index + 1 == len(self.uids):
                    self.finished = True
                    self.finished_reason = "all_uids_processed"
                    self.events.append({"event": "uid_list_complete", "at": now})
                else:
                    self._prepare_next_uid()
                    self.events.append(
                        {
                            "event": "uid_advanced",
                            "at": now,
                            "uid": self.text_value,
                            "index": self.current_uid_index + 1,
                            "total": len(self.uids),
                        }
                    )
            elif now - self.growth_since >= self.unknown_screen_timeout_s:
                self._pause("support list did not return", frame)
            return
        if self.growth_phase == "await_support_confirmation":
            if self.supported.detect(frame) is not None:
                if not self.input.gate.ready():
                    return
                outside = Match(1.0, Rect(15, round(frame.image.shape[0] * 0.55), 20, 20))
                if not self._act({"type": "click"}, outside, frame):
                    return
                assert self.pending_name is not None
                self.seen_names.append(self.pending_name)
                self.pending_name = None
                self.growth_phase = "await_close"
                self.growth_since = now
                self.events.append({"event": "growth_support_confirmed", "at": now})
            elif now - self.growth_since >= self.unknown_screen_timeout_s:
                self._pause("Tatari support was not confirmed", frame)
            return
        if self.growth_phase == "await_close":
            if self.panel.label.detect(frame) is None and self.arrival.detect(frame) is not None:
                self.resume_after_target()
                self.growth_phase = "house"
                self.events.append({"event": "growth_panel_closed", "at": now})
            elif now - self.growth_since >= self.change_timeout_s:
                self._pause("Tatari panel did not close", frame)
            return
        try:
            result = self.panel.read(frame)
        except UnknownGlyph as error:
            self._pause(f"Unreadable growth percentage: {error}", frame)
            return
        if result is None:
            if now - self.growth_since >= self.unknown_screen_timeout_s:
                self._pause("Tatari growth panel not found", frame)
            return
        if not self.input.gate.ready():
            return
        self.events.append(
            {
                "event": "growth_read",
                "percentage": result.percentage,
                "threshold": self.min_growth_percent,
                "at": now,
            }
        )
        point = self.last_target_point
        if point is None:
            self._pause("Tatari badge position unavailable", frame)
            return
        duplicate = any(
            self.panel.same_name(name, result.name_signature)
            and abs(point.x - previous.x) <= 55
            and abs(point.y - previous.y) <= 55
            for previous, name in zip(self.ignored_targets, self.seen_names, strict=True)
        )
        if not duplicate and result.percentage >= self.min_growth_percent:
            if not self._act({"type": "click"}, result.support, frame):
                return
            self.pending_name = result.name_signature.copy()
            self.growth_phase = "await_support_confirmation"
            self.growth_since = now
            self.events.append({"event": "growth_support_clicked", "at": now})
            return
        outside = Match(1.0, Rect(15, round(frame.image.shape[0] * 0.55), 20, 20))
        if not self._act({"type": "click"}, outside, frame):
            return
        self.seen_names.append(result.name_signature.copy())
        self.growth_phase = "await_close"
        self.growth_since = now
        self.events.append(
            {"event": "growth_duplicate" if duplicate else "growth_rejected", "at": now}
        )
