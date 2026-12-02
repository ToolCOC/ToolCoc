"""Recognize a campaign defeat and limit retries per stage and AVD."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from gametool.core import Frame, FrameSource, InputController, Point


@dataclass(frozen=True, slots=True)
class CampaignRetryOutcome:
    frame: Frame
    stage: str | None
    losses: int
    reason: str


class CampaignLossLimitReached(RuntimeError):
    def __init__(self, outcome: CampaignRetryOutcome):
        super().__init__(f"Campaign stage {outcome.stage} lost {outcome.losses} times")
        self.outcome = outcome


class CampaignLossTracker:
    def __init__(self, path: Path, serial: str):
        self.path = path
        self.serial = serial

    def _read(self) -> dict[str, dict[str, int]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            accounts = data.get("accounts", {})
            if isinstance(accounts, dict):
                return accounts
        except (OSError, ValueError, AttributeError):
            pass
        return {}

    def _write(self, accounts: dict[str, dict[str, int]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".tmp")
        draft.write_text(json.dumps({"accounts": accounts}, ensure_ascii=False), encoding="utf-8")
        draft.replace(self.path)

    def count(self, stage: str) -> int:
        value = self._read().get(self.serial, {}).get(stage, 0)
        return value if type(value) is int and 0 <= value <= 3 else 0

    def record(self, stage: str) -> int:
        accounts = self._read()
        current = self.count(stage)
        value = min(3, current + 1)
        accounts.setdefault(self.serial, {})[stage] = value
        self._write(accounts)
        return value

    def clear(self, stage: str) -> None:
        accounts = self._read()
        accounts.get(self.serial, {}).pop(stage, None)
        self._write(accounts)


def retry_if_defeated(
    frame: Frame,
    source: FrameSource,
    controller: InputController,
    detect_retry: Callable[[np.ndarray], Point | None],
    deployment_bar_visible: Callable[[np.ndarray], bool],
    read_stage: Callable[[np.ndarray], tuple[int, int] | None],
    tracker: CampaignLossTracker,
    *,
    stage_hint: str | None = None,
) -> CampaignRetryOutcome | None:
    point = detect_retry(frame.image)
    if point is None:
        return None
    losses = tracker.record(stage_hint) if stage_hint is not None else 0
    if losses >= 3:
        return CampaignRetryOutcome(frame, stage_hint, losses, "loss_limit")
    controller.tap(point)
    current = frame
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        time.sleep(0.5)
        next_frame = source.latest()
        if next_frame is None:
            break
        current = next_frame
        if not deployment_bar_visible(current.image):
            continue
        stage_code = read_stage(current.image)
        if stage_code is None:
            continue
        stage = f"{stage_code[0]}-{stage_code[1]}"
        if stage_hint is not None and stage != stage_hint:
            return CampaignRetryOutcome(current, stage, losses, "stage_changed")
        if stage_hint is None:
            losses = tracker.record(stage)
        return CampaignRetryOutcome(
            current, stage, losses, "loss_limit" if losses >= 3 else "retry"
        )
    return CampaignRetryOutcome(current, stage_hint, losses, "retry_unverified")
