from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from gametool.core import Clock, Frame, Point, Rect
from gametool.engine import GatedInput, Runner
from gametool.vision import TemplateMatcher


@dataclass(frozen=True)
class ProgressObservation:
    yellow_left: int
    yellow_right: int
    marker_left: int
    marker_right: int
    track_left: int
    track_right: int

    @property
    def marker_center(self) -> float:
        return (self.marker_left + self.marker_right) / 2

    @property
    def ready(self) -> bool:
        return self.yellow_left <= self.marker_center <= self.yellow_right


class FishingProgressDetector:
    def __init__(self, asset_root: Path):
        self.bar = TemplateMatcher.from_file(
            asset_root / "fishing/progress_cap.png",
            [0.9375, 0.94, 1.0],
            0.82,
            roi=Rect(90, 480, 150, 440),
        )

    def observe(self, image: np.ndarray) -> ProgressObservation | None:
        cap = self.bar.match(image)
        if cap is None:
            return None
        x0 = cap.rect.x + 25
        x1 = min(image.shape[1], cap.rect.x + 315)
        y0 = cap.rect.y + 3
        y1 = min(image.shape[0], cap.rect.y + cap.rect.h)
        hsv = cv2.cvtColor(image[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
        yellow = hsv[27:45]
        yellow_columns = np.flatnonzero(
            np.count_nonzero(
                (yellow[:, :, 0] >= 15)
                & (yellow[:, :, 0] <= 40)
                & (yellow[:, :, 1] >= 100)
                & (yellow[:, :, 2] >= 130),
                axis=0,
            )
            >= 5
        )
        marker_columns = np.flatnonzero(
            np.count_nonzero(
                ((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 170))
                & (hsv[:, :, 1] >= 90)
                & (hsv[:, :, 2] >= 70),
                axis=0,
            )
            >= 8
        )
        if not len(yellow_columns) or not len(marker_columns):
            return None
        return ProgressObservation(
            x0 + int(yellow_columns[0]),
            x0 + int(yellow_columns[-1]),
            x0 + int(marker_columns[0]),
            x0 + int(marker_columns[-1]),
            cap.rect.x + 41,
            cap.rect.x + 275,
        )


class FishingTimingPredictor:
    def __init__(self) -> None:
        self.previous: tuple[float, float] | None = None
        self.direction: int | None = None
        self.uncertainty = float("inf")

    def reset(self) -> None:
        self.previous = None
        self.direction = None
        self.uncertainty = float("inf")

    @staticmethod
    def _reflected(phase: float, left: int, right: int) -> float:
        distance = right - left
        position = phase % (2 * distance)
        return left + min(position, 2 * distance - position)

    def predict(
        self, observation: ProgressObservation, observed_at: float, now: float
    ) -> float | None:
        center = observation.marker_center
        previous = self.previous
        self.previous = (observed_at, center)
        if previous is None:
            return None
        elapsed = observed_at - previous[0]
        if not 0 < elapsed <= 1.2:
            self.direction = None
            self.uncertainty = float("inf")
            return None
        horizon = max(0, now - observed_at) + 0.01
        if horizon > 1.2:
            self.uncertainty = float("inf")
            return None
        distance = observation.track_right - observation.track_left
        candidates = []
        for direction in (self.direction,) if self.direction is not None else (-1, 1):
            phase = previous[1] - observation.track_left
            if direction < 0:
                phase = 2 * distance - phase
            next_phase = (phase + 178 * elapsed) % (2 * distance)
            expected = self._reflected(next_phase, observation.track_left, observation.track_right)
            candidates.append((abs(expected - center), next_phase))
        error, next_phase = min(candidates)
        if error > 20:
            self.direction = None
            self.uncertainty = float("inf")
            return None
        if len(candidates) == 2 and abs(candidates[0][0] - candidates[1][0]) < 3:
            self.direction = None
            self.uncertainty = float("inf")
            return None
        self.direction = 1 if next_phase < distance else -1
        phase = center - observation.track_left
        if self.direction < 0:
            phase = 2 * distance - phase
        self.uncertainty = max(4, error + horizon * 20)
        return self._reflected(
            phase + 178 * horizon,
            observation.track_left,
            observation.track_right,
        )

    def next_center_delay(self, observation: ProgressObservation, now: float) -> float | None:
        if self.direction is None or self.previous is None:
            return None
        distance = observation.track_right - observation.track_left
        phase = observation.marker_center - observation.track_left
        if self.direction < 0:
            phase = 2 * distance - phase
        phase = (phase + 178 * (max(0, now - self.previous[0]) + 0.01)) % (2 * distance)
        target = (observation.yellow_left + observation.yellow_right) / 2 - observation.track_left
        return (
            min(
                (target - phase) % (2 * distance),
                (2 * distance - target - phase) % (2 * distance),
            )
            / 178
        )


class FishingResultDetector:
    def claim_point(self, image: np.ndarray) -> Point | None:
        height, width = image.shape[:2]
        top = image[
            round(height * 0.07) : round(height * 0.18), round(width * 0.07) : round(width * 0.33)
        ]
        if float(cv2.cvtColor(top, cv2.COLOR_BGR2GRAY).mean()) >= 100:
            return None
        x0, y0 = round(width * 0.18), round(height * 0.7)
        region = image[y0 : round(height * 0.95), x0 : round(width * 0.82)]
        hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
        green = cv2.inRange(hsv, (35, 70, 70), (85, 255, 255))
        count, _, stats, _ = cv2.connectedComponentsWithStats(green)
        for x, y, w, h, area in sorted(stats[1:count], key=lambda item: item[4], reverse=True):
            if (
                width * 0.32 <= w <= width * 0.6
                and height * 0.035 <= h <= height * 0.1
                and area >= width * height * 0.012
            ):
                return Point(x0 + int(x + w / 2), y0 + int(y + h / 2))
        return None

    def dismiss_point(self, image: np.ndarray) -> Point | None:
        height, width = image.shape[:2]
        top = image[round(height * 0.07) : round(height * 0.18), 40:180]
        top_brightness = float(cv2.cvtColor(top, cv2.COLOR_BGR2GRAY).mean())
        if top_brightness >= 100:
            return None
        panel = image[round(height * 0.33) : round(height * 0.7), 100:440]
        dark = image[round(height * 0.8) : round(height * 0.88), 55:110]
        panel_brightness = float(cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY).mean())
        dark_brightness = float(cv2.cvtColor(dark, cv2.COLOR_BGR2GRAY).mean())
        if (
            panel_brightness >= 80
            and top_brightness < panel_brightness * 0.65
            and dark_brightness < panel_brightness * 0.6
        ):
            return Point(round(width * 0.15), round(height * 0.84))
        return None


class FishingRunner(Runner):
    def __init__(
        self,
        screens: dict[str, dict[str, Any]],
        interrupts: list[dict[str, Any]],
        input_control: GatedInput,
        clock: Clock,
        progress: FishingProgressDetector,
        change_timeout_s: float,
        max_retries: int,
        max_clicks_per_minute: int,
        unknown_screen_timeout_s: float,
        text_value: str | None = None,
    ):
        super().__init__(
            screens,
            interrupts,
            input_control,
            clock,
            change_timeout_s,
            max_retries,
            max_clicks_per_minute,
            unknown_screen_timeout_s,
            text_value=text_value,
        )
        self.progress = progress
        self.predictor = FishingTimingPredictor()
        self.result = FishingResultDetector()
        self.timing_armed = True
        self.timing_clicks = 0
        self.last_progress_at: float | None = None
        self.last_result_click_at: float | None = None
        self.result_clicks = 0
        self.last_reward_click_at: float | None = None
        self.reward_clicks = 0

    def process(self, frame: Frame) -> None:
        if self.paused_reason or self.finished or frame.index == self.last_index:
            return
        now = self.clock.now()
        claim_point = self.result.claim_point(frame.image)
        if claim_point is not None:
            self.last_index = frame.index
            self.unknown_since = None
            self.waiting_screen = None
            if self.last_reward_click_at is None or now - self.last_reward_click_at >= 5:
                if self.reward_clicks >= 3:
                    self._pause("fishing reward did not close", frame)
                    return
                if self.input.gate.ready():
                    self.input.tap(claim_point)
                    self.click_times.append(now)
                    self.events.append(
                        {"event": "click", "screen": "reward", "at": now, "score": 1.0}
                    )
                    self.last_clicked_screen = "reward"
                    self.last_reward_click_at = now
                    self.reward_clicks += 1
            return
        dismiss_point = self.result.dismiss_point(frame.image)
        if dismiss_point is not None:
            self.last_index = frame.index
            self.unknown_since = None
            self.waiting_screen = None
            if self.last_result_click_at is None or now - self.last_result_click_at >= 5:
                if self.result_clicks >= 3:
                    self._pause("fishing result did not close", frame)
                    return
                if self.input.gate.ready():
                    self.input.tap(dismiss_point)
                    self.click_times.append(now)
                    self.events.append(
                        {"event": "click", "screen": "result", "at": now, "score": 1.0}
                    )
                    self.last_clicked_screen = "result"
                    self.last_result_click_at = now
                    self.result_clicks += 1
            return
        observation = self.progress.observe(frame.image)
        if observation is None:
            if self.last_clicked_screen in ("bite", "timing", "result", "reward"):
                home = self.screens["init"]["detectors"][0].detect(frame)
                if home is not None:
                    self.last_index = frame.index
                    self.finished = True
                    self.finished_reason = "returned_to_home"
                    return
            if self.last_progress_at is not None and now - self.last_progress_at >= 1:
                self.timing_armed = True
                self.predictor.reset()
            if (
                self.timing_clicks
                and self.last_progress_at is not None
                and now - self.last_progress_at >= 10
            ):
                self.finished = True
                self.finished_reason = "timing_complete"
                return
            super().process(frame)
            return
        self.last_index = frame.index
        previous_progress_at = self.last_progress_at
        self.last_progress_at = now
        self.unknown_since = None
        self.waiting_screen = None
        now = self.clock.now()
        predicted = self.predictor.predict(observation, frame.timestamp, now)
        uncertainty = self.predictor.uncertainty
        margin = (observation.yellow_right - observation.yellow_left) * 0.25
        ready = (
            predicted is not None
            and observation.yellow_left + margin <= predicted <= observation.yellow_right - margin
            and not (now - frame.timestamp > 0.25 and uncertainty > margin)
        )
        delay = None
        if (
            not ready
            and self.timing_armed
            and predicted is not None
            and now - frame.timestamp <= 0.15
            and uncertainty <= (observation.yellow_right - observation.yellow_left) / 2
        ):
            delay = self.predictor.next_center_delay(observation, now)
            if delay is None or delay > 0.35:
                delay = None
        if not ready and delay is None:
            self.timing_armed = True
            return
        assert predicted is not None
        if not self.timing_armed:
            return
        button = self.screens["bite"]["detectors"][0].detect(frame)
        if button is None:
            return
        if delay is not None:
            delay = self.predictor.next_center_delay(observation, self.clock.now())
            if delay is None or delay > 0.35:
                return
            time.sleep(delay)
            now = self.clock.now()
        self.input.inner.tap(button.rect.center)
        self.click_times.append(now)
        self.events.append(
            {
                "event": "click",
                "screen": "timing",
                "at": now,
                "score": button.score,
                "yellow": [observation.yellow_left, observation.yellow_right],
                "marker": [observation.marker_left, observation.marker_right],
                "predicted": round(predicted, 1),
                "uncertainty": round(uncertainty, 1),
                "frame_age_ms": round(max(0, now - frame.timestamp) * 1000),
                "progress_gap_ms": (
                    round((now - previous_progress_at) * 1000)
                    if previous_progress_at is not None
                    else None
                ),
                "scheduled_ms": round(delay * 1000) if delay is not None else 0,
            }
        )
        self.last_clicked_screen = "timing"
        self.timing_armed = False
        self.timing_clicks += 1
