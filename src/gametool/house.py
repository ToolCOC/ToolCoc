from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, cast

import cv2
import numpy as np

from gametool.core import Frame, Match, Point, Rect
from gametool.engine import Runner
from gametool.vision import TemplateDetector, TemplateMatcher


def make_house_arrival_detector(asset_root: Path) -> TemplateDetector:
    return TemplateDetector(
        TemplateMatcher.from_file(
            asset_root / "common/btn_like.png",
            [0.9375],
            0.80,
            mask_path=asset_root / "common/btn_like_mask.png",
            roi=Rect(430, 760, 105, 155),
        )
    )


@dataclass(frozen=True)
class CameraMotion:
    scale: float
    dx: float
    dy: float


def estimate_camera_motion(before: np.ndarray, after: np.ndarray) -> CameraMotion | None:
    if before.shape != after.shape or before.ndim != 3:
        return None
    height, width = before.shape[:2]
    y0, y1 = round(height * 0.18), round(height * 0.85)
    x0, x1 = round(width * 0.08), round(width * 0.92)
    first = cv2.cvtColor(before[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    second = cv2.cvtColor(after[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    orb = cast(Any, cv2).ORB_create(nfeatures=1500, scaleFactor=1.1)
    first_points, first_descriptors = orb.detectAndCompute(first, None)
    second_points, second_descriptors = orb.detectAndCompute(second, None)
    if first_descriptors is None or second_descriptors is None:
        return None
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(first_descriptors, second_descriptors, k=2)
    good = [
        pair[0] for pair in matches if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance
    ]
    if len(good) < 10:
        return None
    source = np.asarray([first_points[item.queryIdx].pt for item in good], dtype=np.float32)
    target = np.asarray([second_points[item.trainIdx].pt for item in good], dtype=np.float32)
    matrix, inliers = cv2.estimateAffinePartial2D(
        source, target, method=cv2.RANSAC, ransacReprojThreshold=3
    )
    if matrix is None or inliers is None or int(inliers.sum()) < 8:
        return None
    return CameraMotion(
        math.hypot(float(matrix[0, 0]), float(matrix[0, 1])),
        float(matrix[0, 2]),
        float(matrix[1, 2]),
    )


class HouseDetector(Protocol):
    def detect(self, frame: Frame) -> Match | None: ...


class HouseScanRunner(Runner):
    def __init__(
        self,
        base: Runner,
        arrival: HouseDetector,
        target: HouseDetector,
        entry_screen: str,
    ):
        super().__init__(
            base.screens,
            base.interrupts,
            base.input,
            base.clock,
            base.change_timeout_s,
            base.max_retries,
            base.max_clicks_per_minute,
            base.unknown_screen_timeout_s,
            base.retreat_at,
            base.text_value,
        )
        self.arrival = arrival
        self.target = target
        self.entry_screen = entry_screen
        self.phase: Literal["search", "await_house", "zoom", "await_zoom", "scan", "await_pan"] = (
            "search"
        )
        self.house_wait_since: float | None = None
        self.zoom_before: np.ndarray | None = None
        self.zoom_attempts = 0
        self.zoom_changed = False
        self.zoom_stable = 0
        self.zoom_unreadable = 0
        self.pan_direction: Literal["left", "right"] = "left"
        self.pan_before: np.ndarray | None = None
        self.pan_attempts = 0
        self.pan_stable = 0
        self.pan_unreadable = 0
        self.ignored_targets: list[Point] = []
        self.last_target_point: Point | None = None

    def resume_after_target(self) -> None:
        if self.finished_reason != "house_target_selected" or self.last_target_point is None:
            raise RuntimeError("No house target to resume after")
        self.ignored_targets.append(self.last_target_point)
        self.last_target_point = None
        self.finished = False
        self.finished_reason = None
        self.phase = "scan"
        self.pan_stable = 0

    def _detect_target(self, frame: Frame) -> Match | None:
        image = frame.image.copy() if self.ignored_targets else frame.image
        for _ in range(len(self.ignored_targets) + 1):
            match = self.target.detect(Frame(image, frame.timestamp, frame.index))
            if match is None:
                return None
            if not any(
                abs(match.rect.center.x - point.x) <= 25
                and abs(match.rect.center.y - point.y) <= 25
                for point in self.ignored_targets
            ):
                return match
            x, y = match.rect.center.x, match.rect.center.y
            image[max(0, y - 28) : y + 29, max(0, x - 28) : x + 29] = 0
        return None

    def _on_scan_exhausted(self, frame: Frame) -> None:
        self._pause("house target not found", frame)

    def process(self, frame: Frame) -> None:
        if self.phase == "search":
            super().process(frame)
            if self.finished and self.finished_reason == self.entry_screen:
                self.finished = False
                self.finished_reason = None
                self.phase = "await_house"
                self.house_wait_since = self.clock.now()
            return
        if self.paused_reason or self.finished or frame.index == self.last_index:
            return
        self.last_index = frame.index
        now = self.clock.now()
        if self.phase == "await_house":
            if self.arrival.detect(frame) is not None:
                self.phase = "zoom"
                self.events.append({"event": "house_arrived", "at": now})
            elif (
                self.house_wait_since is not None
                and now - self.house_wait_since >= self.unknown_screen_timeout_s
            ):
                self._pause("house arrival timeout", frame)
            return
        if self.phase == "zoom":
            if not self.input.gate.ready():
                return
            if self.zoom_attempts >= 16:
                self._pause("zoom limit could not be confirmed", frame)
                return
            if not self._act({"type": "zoom_out"}, Match(1.0, Rect(0, 0, 1, 1)), frame):
                return
            self.zoom_before = frame.image.copy()
            self.zoom_attempts += 1
            self.phase = "await_zoom"
            self.events.append({"event": "zoom", "attempt": self.zoom_attempts, "at": now})
            return
        if self.phase == "await_zoom":
            if not self.input.gate.ready():
                return
            assert self.zoom_before is not None
            motion = estimate_camera_motion(self.zoom_before, frame.image)
            if motion is None:
                self.zoom_unreadable += 1
                if self.zoom_unreadable >= 3:
                    self._pause("zoom motion could not be measured", frame)
                else:
                    self.phase = "zoom"
                return
            self.zoom_unreadable = 0
            if motion.scale < 0.985:
                self.zoom_changed = True
                self.zoom_stable = 0
                self.phase = "zoom"
            elif motion.scale <= 1.015:
                self.zoom_stable += 1
                if self.zoom_stable >= 2:
                    if not self.zoom_changed:
                        self._pause("LDPlayer zoom did not respond", frame)
                    else:
                        self.phase = "scan"
                else:
                    self.phase = "zoom"
            else:
                self._pause("zoom moved in the wrong direction", frame)
            return
        match = self._detect_target(frame) if self.phase == "scan" else None
        if match is not None:
            if not self.input.gate.ready() or not self._act({"type": "click"}, match, frame):
                return
            self.finished = True
            self.finished_reason = "house_target_selected"
            self.last_target_point = match.rect.center
            self.events.append(
                {"event": "click", "screen": "house_target", "at": now, "score": match.score}
            )
            return
        if not self.input.gate.ready():
            return
        if self.phase == "scan":
            if self.pan_attempts >= 16:
                self._pause("house edge could not be confirmed", frame)
                return
            width, height = frame.image.shape[1], frame.image.shape[0]
            left, right, y = round(width * 0.25), round(width * 0.75), round(height * 0.62)
            start, end = (left, right) if self.pan_direction == "left" else (right, left)
            if not self._act(
                {"type": "swipe", "start": [start, y], "end": [end, y], "duration_ms": 400},
                Match(1.0, Rect(0, 0, 1, 1)),
                frame,
            ):
                return
            self.pan_before = frame.image.copy()
            self.pan_attempts += 1
            self.phase = "await_pan"
            self.events.append(
                {
                    "event": "pan",
                    "direction": self.pan_direction,
                    "attempt": self.pan_attempts,
                    "at": now,
                }
            )
            return
        assert self.pan_before is not None
        motion = estimate_camera_motion(self.pan_before, frame.image)
        if motion is None:
            self.pan_unreadable += 1
            if self.pan_unreadable >= 3:
                self._pause("house camera motion could not be measured", frame)
            else:
                self.phase = "scan"
            return
        self.pan_unreadable = 0
        if abs(motion.dx) >= 5:
            self.ignored_targets = [
                Point(round(point.x + motion.dx), round(point.y + motion.dy))
                for point in self.ignored_targets
            ]
        if abs(motion.dx) < 5 and abs(motion.scale - 1) < 0.02:
            self.pan_stable += 1
            if self.pan_stable >= 2:
                if self.pan_direction == "left":
                    self.pan_direction = "right"
                    self.pan_attempts = 0
                    self.pan_stable = 0
                    self.phase = "scan"
                else:
                    self._on_scan_exhausted(frame)
            else:
                self.phase = "scan"
        else:
            self.pan_stable = 0
            self.phase = "scan"
