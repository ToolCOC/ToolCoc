"""Recognize campaign defeats and limit retries per deployed formation and AVD."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import numpy as np

from gametool.core import Frame, FrameSource, InputController, Point


@dataclass(frozen=True, slots=True)
class CampaignRetryOutcome:
    frame: Frame
    stage: str | None
    reason: str


class CampaignLossTracker:
    def __init__(self, path: Path, serial: str):
        self.path = path
        self.serial = serial

    def _read(self) -> dict[str, dict[str, str | int]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            accounts = data.get("accounts", {})
            if isinstance(accounts, dict):
                return cast(dict[str, dict[str, str | int]], accounts)
        except (OSError, ValueError, AttributeError):
            pass
        return {}

    def _write(self, accounts: dict[str, dict[str, str | int]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps({"accounts": accounts}, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)

    def deployed_signature(self) -> tuple[tuple[int, int, str], ...] | None:
        stored = self._read().get(self.serial, {}).get("formation")
        if not isinstance(stored, str) or not stored:
            return None
        try:
            parsed = json.loads(stored)
        except ValueError:
            return None
        if not isinstance(parsed, list) or not parsed:
            return None
        if not all(
            isinstance(cell, list)
            and len(cell) == 3
            and type(cell[0]) is int
            and type(cell[1]) is int
            and isinstance(cell[2], str)
            for cell in parsed
        ):
            return None
        return tuple((cell[0], cell[1], cell[2]) for cell in parsed)

    def remember_deployed(self, signature: tuple[tuple[int, int, str], ...]) -> None:
        accounts = self._read()
        state = accounts.setdefault(self.serial, {})
        previous = state.get("formation")
        serialized = json.dumps(signature, ensure_ascii=False)
        if isinstance(previous, str) and previous and previous != serialized:
            state["losses"] = 0
        state["formation"] = serialized
        self._write(accounts)

    def count(self) -> int:
        value = self._read().get(self.serial, {}).get("losses", 0)
        return value if type(value) is int and 0 <= value <= 3 else 0

    def record(self) -> int:
        accounts = self._read()
        current = self.count()
        value = min(3, current + 1)
        accounts.setdefault(self.serial, {})["losses"] = value
        self._write(accounts)
        return value


def retry_if_defeated(
    frame: Frame,
    source: FrameSource,
    controller: InputController,
    detect_retry: Callable[[np.ndarray], Point | None],
    deployment_bar_visible: Callable[[np.ndarray], bool],
    read_stage: Callable[[np.ndarray], tuple[int, int] | None],
) -> CampaignRetryOutcome | None:
    if deployment_bar_visible(frame.image):
        return None
    point = detect_retry(frame.image)
    if point is None:
        return None
    controller.tap(point)
    clicked_at = time.monotonic()
    current = frame
    deadline = clicked_at + 15
    while time.monotonic() < deadline:
        time.sleep(0.5)
        next_frame = source.latest()
        if next_frame is None:
            continue
        current = next_frame
        if deployment_bar_visible(current.image):
            stage_code = read_stage(current.image)
            if stage_code is not None:
                stage = f"{stage_code[0]}-{stage_code[1]}"
                return CampaignRetryOutcome(current, stage, "retry")
        retry_point = detect_retry(current.image)
        if retry_point is not None:
            if time.monotonic() - clicked_at >= 2:
                controller.tap(retry_point)
                clicked_at = time.monotonic()
            continue
    return CampaignRetryOutcome(current, None, "retry_unverified")
