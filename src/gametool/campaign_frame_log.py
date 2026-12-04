"""Keep deployment screenshots in memory until a failure needs investigation."""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

FRAME_LOG_INTERVAL_S = 0.18
FRAME_LOG_TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S_%f"


class CampaignFrameLog:
    def __init__(self) -> None:
        self.frames: deque[tuple[float, bytes]] = deque(maxlen=1800)
        self.last_capture_at: float | None = None

    def capture(
        self,
        image: np.ndarray,
        timestamp: float,
        normalize: Callable[[np.ndarray], np.ndarray] | None = None,
        *,
        force: bool = False,
    ) -> None:
        if (
            not force
            and self.last_capture_at is not None
            and timestamp - self.last_capture_at < FRAME_LOG_INTERVAL_S
        ):
            return
        self.last_capture_at = timestamp
        frame = normalize(image) if normalize is not None else image
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            self.frames.append((timestamp, encoded.tobytes()))

    def save(self, output: Path) -> Path | None:
        if not self.frames:
            return None
        folder = output / "deployment_frames" / datetime.now().strftime(FRAME_LOG_TIMESTAMP_FORMAT)
        folder.mkdir(parents=True)
        first = self.frames[0][0]
        with (folder / "timeline.jsonl").open("w", encoding="utf-8") as timeline:
            for index, (timestamp, data) in enumerate(self.frames, start=1):
                filename = f"{index:04d}.jpg"
                (folder / filename).write_bytes(data)
                timeline.write(
                    json.dumps({"frame": filename, "elapsed_s": round(timestamp - first, 3)}) + "\n"
                )
        return folder
