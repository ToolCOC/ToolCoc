from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from gametool.core import Frame, Rect
from gametool.desktop.adapters import AdbClient, AdbFrameSource


def locate_mac_emulator() -> Rect:
    script = Path(__file__).resolve().parents[2] / "scripts/locate-mac-emulator.swift"
    result = subprocess.run(
        ["swift", str(script)], capture_output=True, text=True, check=False, timeout=30
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Could not locate Android emulator window")
    x, y, width, height = (int(value) for value in result.stdout.split())
    return Rect(x, y, width, height)


def find_game_viewport(window: np.ndarray, reference: np.ndarray) -> Rect:
    height, width = window.shape[:2]
    if abs(width / height - reference.shape[1] / reference.shape[0]) <= 0.015:
        return Rect(0, 0, width, height)
    gray = cv2.cvtColor(window, cv2.COLOR_BGR2GRAY)
    best_score = 0.0
    best_rect: Rect | None = None
    for candidate_width in range(
        max(200, round(width * 0.4)), min(width, round(height * 0.65)) + 1, 4
    ):
        candidate_height = round(candidate_width * reference.shape[0] / reference.shape[1])
        if candidate_height > height:
            continue
        template = cv2.resize(
            reference, (candidate_width, candidate_height), interpolation=cv2.INTER_AREA
        )
        result = cv2.matchTemplate(
            gray, cv2.cvtColor(template, cv2.COLOR_BGR2GRAY), cv2.TM_CCOEFF_NORMED
        )
        _, score, _, point = cv2.minMaxLoc(result)
        if score > best_score:
            best_score = score
            best_rect = Rect(point[0], point[1], candidate_width, candidate_height)
    if best_rect is None or best_score < 0.55:
        raise RuntimeError(
            "Could not see the game inside the Android emulator window; keep the emulator visible and uncovered"
        )
    return best_rect


class MacFrameSource(AdbFrameSource):
    def __init__(
        self,
        adb: AdbClient,
        capture: Any | None = None,
        window_locator: Callable[[], Rect] = locate_mac_emulator,
    ):
        super().__init__(adb)
        self.last_backend = "mac"
        if capture is None:
            mss_module: Any = import_module("mss")
            capture = mss_module.MSS()
        self.capture = capture
        self.window_locator = window_locator
        self.screen_rect: Rect | None = None

    def _grab(self, rect: Rect) -> np.ndarray:
        shot = self.capture.grab({"left": rect.x, "top": rect.y, "width": rect.w, "height": rect.h})
        return cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2BGR)

    def start(self) -> None:
        super().start()
        try:
            reference = super().latest()
            if reference is None:
                raise RuntimeError("Could not capture Android reference frame")
            window = self.window_locator()
            viewport = find_game_viewport(self._grab(window), reference.image)
            self.screen_rect = Rect(
                window.x + viewport.x,
                window.y + viewport.y,
                viewport.w,
                viewport.h,
            )
        except Exception:
            self.stop()
            raise

    def latest(self) -> Frame | None:
        if not self.running or self.screen_rect is None:
            return None
        image = self._grab(self.screen_rect)
        captured_at = time.monotonic()
        self.index += 1
        return Frame(self.normalizer.normalize(image), captured_at, self.index)

    def stop(self) -> None:
        super().stop()
        self.capture.close()
