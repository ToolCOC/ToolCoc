"""Plan and execute campaign board swaps after the recommended roster is complete."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from math import hypot

import numpy as np

from gametool.campaign_board_assignment import assign_families
from gametool.campaign_board_memory import CampaignBoardMemory, verified_retained_positions
from gametool.campaign_formations import FormationLookup
from gametool.campaign_recall import (
    CampaignBoardDetector,
    CampaignBoardGrid,
    CampaignSlot,
    campaign_board_grid,
    recall_slot_reason,
)
from gametool.core import Frame, FrameSource, InputController, Point


@dataclass(frozen=True, slots=True)
class CampaignSwap:
    name: str
    source: tuple[int, int]
    target: tuple[int, int]
    displaced: str | None


@dataclass(frozen=True, slots=True)
class ArrangementOutcome:
    frame: Frame
    planned: tuple[CampaignSwap, ...]
    sent: tuple[CampaignSwap, ...]
    verified: bool
    reason: str
    unresolved: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BattleOutcome:
    frame: Frame
    started: bool


def start_auto_battle(
    source: FrameSource,
    controller: InputController,
    deployment_bar_visible: Callable[[np.ndarray], bool],
) -> BattleOutcome:
    """Start battle and wait for the deployment bar to leave the screen."""
    controller.tap(Point(425, 900))
    deadline = time.monotonic() + 20
    while True:
        time.sleep(1)
        frame = source.latest()
        if frame is None:
            raise RuntimeError("Campaign battle screenshot is missing")
        if not deployment_bar_visible(frame.image):
            return BattleOutcome(frame, True)
        if time.monotonic() >= deadline:
            return BattleOutcome(frame, False)


def plan_swaps(
    current: dict[tuple[int, int], str], targets: dict[str, tuple[int, int]]
) -> tuple[CampaignSwap, ...]:
    """Place every Tatari with the fewest direct swaps, without moving a correct unit."""
    if (
        len(set(current.values())) != len(current)
        or set(current.values()) != set(targets)
        or len(set(targets.values())) != len(targets)
        or any(
            not (1 <= row <= 5 and 1 <= column <= 5)
            for row, column in (*current, *targets.values())
        )
    ):
        raise ValueError("Campaign board and formation must have unique matching Tatari and cells")
    state = dict(current)
    by_name = {name: position for position, name in state.items()}
    swaps: list[CampaignSwap] = []
    while misplaced := [name for name in targets if by_name[name] != targets[name]]:
        name = next(
            (name for name in misplaced if targets[name] in state),
            misplaced[0],
        )
        source = by_name[name]
        target = targets[name]
        displaced = state.get(target)
        state[target] = state.pop(source)
        by_name[name] = target
        if displaced is not None:
            state[source] = displaced
            by_name[displaced] = source
        swaps.append(CampaignSwap(name, source, target, displaced))
    return tuple(swaps)


def plan_empty_moves(
    current: dict[tuple[int, int], str],
    targets: dict[str, tuple[int, int]],
    *,
    grid: CampaignBoardGrid | None = None,
) -> tuple[CampaignSwap, ...]:
    """Plan a complete rearrangement using only empty destination cells."""
    if len(set(current.values())) != len(current) or set(current.values()) != set(targets):
        raise ValueError("Campaign board and formation must contain the same unique families")
    grid = grid or CampaignBoardGrid(False)
    state = dict(current)
    by_name = {name: position for position, name in state.items()}
    moves: list[CampaignSwap] = []

    def move(name: str, destination: tuple[int, int]) -> None:
        source = by_name[name]
        if destination in state:
            raise ValueError("Campaign move destination is occupied")
        state[destination] = state.pop(source)
        by_name[name] = destination
        moves.append(CampaignSwap(name, source, destination, None))

    while misplaced := [name for name, target in targets.items() if by_name[name] != target]:
        ready = next((name for name in misplaced if targets[name] not in state), None)
        if ready is not None:
            move(ready, targets[ready])
            continue
        buffer = next(
            position
            for position in ((row, column) for row in range(1, 6) for column in range(1, 6))
            if position not in state and position not in targets.values()
        )
        move(state[targets[misplaced[0]]], buffer)
    safe: list[CampaignSwap] = []
    state = dict(current)
    for step in moves:
        source = grid.center(*step.source)
        target = grid.center(*step.target)
        if hypot(source.x - target.x, source.y - target.y) < 110:
            empty = (
                (row, column)
                for row in range(1, 6)
                for column in range(1, 6)
                if (row, column) not in state and (row, column) != step.target
            )
            buffer = max(
                empty,
                key=lambda position: min(
                    hypot(source.x - grid.center(*position).x, source.y - grid.center(*position).y),
                    hypot(target.x - grid.center(*position).x, target.y - grid.center(*position).y),
                ),
            )
            middle = grid.center(*buffer)
            if min(
                hypot(source.x - middle.x, source.y - middle.y),
                hypot(target.x - middle.x, target.y - middle.y),
            ) < 110:
                raise ValueError("No safe campaign drag route through an empty cell")
            safe.append(CampaignSwap(step.name, step.source, buffer, None))
            safe.append(CampaignSwap(step.name, buffer, step.target, None))
        else:
            safe.append(step)
        state[step.target] = state.pop(step.source)
    return tuple(safe)


def _board_map(
    slots: tuple[CampaignSlot, ...], recommended: set[str]
) -> dict[tuple[int, int], str] | None:
    if len(slots) != 25:
        return None
    current: dict[tuple[int, int], str] = {}
    for slot in slots:
        if slot.badge_pixels < 50:
            continue
        if recall_slot_reason(slot, recommended) != "recommended":
            return None
        current[(slot.row, slot.column)] = slot.candidates[0].tatari.family.casefold()
    if len(set(current.values())) != len(current):
        return None
    return current


def arrange_formation(
    frame: Frame,
    lookup: FormationLookup,
    source: FrameSource,
    controller: InputController,
    board: CampaignBoardDetector,
    read_count: Callable[[np.ndarray], int | None],
    *,
    can_act: Callable[[np.ndarray], bool] = lambda image: True,
    prior_board: CampaignBoardMemory | None = None,
    on_observed_board: Callable[[dict[tuple[int, int], str], np.ndarray], None] | None = None,
    should_stop: Callable[[], bool] = lambda: False,
    max_drags: int = 40,
    max_duration_s: float = 120,
    max_batches: int = 10,
) -> ArrangementOutcome:
    """Send up to seven predicted drags, then rebuild the plan from the board."""
    if lookup.formation is None:
        raise ValueError("Campaign formation is missing")
    if not can_act(frame.image):
        return ArrangementOutcome(frame, (), (), False, "screen_unavailable")
    targets = {
        placement.tatari.family.casefold(): (placement.row, placement.column)
        for placement in lookup.positions
    }
    if read_count(frame.image) != len(targets):
        return ArrangementOutcome(frame, (), (), False, "incomplete")
    if should_stop():
        return ArrangementOutcome(frame, (), (), False, "stopped")
    references = {
        placement.tatari.family.casefold(): placement.tatari for placement in lookup.positions
    }
    recommended = set(targets)
    if hasattr(board, "templates"):
        current = assign_families(
            frame.image,
            board,
            recommended,
            anchors=verified_retained_positions(frame.image, prior_board, recommended),
        )
        for _ in range(2):
            if current is not None:
                break
            time.sleep(0.4)
            refreshed = source.latest()
            if refreshed is None:
                break
            frame = refreshed
            current = assign_families(
                frame.image,
                board,
                recommended,
                anchors=verified_retained_positions(frame.image, prior_board, recommended),
            )
    else:
        current = _board_map(board.rank_slots(frame.image, recommended), recommended)
    if current is None or set(current.values()) != set(targets):
        unresolved = tuple(
            references[name].name
            for name in targets
            if current is None or name not in current.values()
        )
        return ArrangementOutcome(frame, (), (), False, "board_unverified", unresolved)
    if on_observed_board is not None:
        on_observed_board(current, frame.image)
    planned: list[CampaignSwap] = []
    sent: list[CampaignSwap] = []
    current_frame = frame
    deadline = time.monotonic() + max_duration_s
    calibrated = False
    for _ in range(max_batches):
        batch = plan_empty_moves(
            current, targets, grid=campaign_board_grid(current_frame.image)
        )[:7 if calibrated else 1]
        if not batch:
            return ArrangementOutcome(current_frame, tuple(planned), tuple(sent), True, "complete")
        if len(sent) + len(batch) > max_drags:
            return ArrangementOutcome(current_frame, tuple(planned), tuple(sent), False, "move_limit")
        planned.extend(batch)
        before_batch = current.copy()
        before_frame = current_frame
        for swap in batch:
            if should_stop() or time.monotonic() >= deadline:
                reason = "stopped" if should_stop() else "time_limit"
                return ArrangementOutcome(current_frame, tuple(planned), tuple(sent), False, reason)
            if not can_act(current_frame.image):
                return ArrangementOutcome(
                    current_frame, tuple(planned), tuple(sent), False, "screen_unavailable"
                )
            grid = campaign_board_grid(current_frame.image)
            controller.swipe(grid.center(*swap.source), grid.center(*swap.target), 1200)
            sent.append(swap)
            time.sleep(0.2)
        time.sleep(1)
        current = None
        observed_count = None
        for _ in range(3):
            captured = source.latest()
            if captured is None:
                return ArrangementOutcome(current_frame, tuple(planned), tuple(sent), False, "capture_missing")
            current_frame = captured
            if not can_act(captured.image):
                return ArrangementOutcome(
                    current_frame, tuple(planned), tuple(sent), False, "screen_unavailable"
                )
            observed_count = read_count(captured.image)
            if observed_count == len(targets):
                current = (
                    assign_families(
                        current_frame.image,
                        board,
                        recommended,
                        anchors=verified_retained_positions(
                            current_frame.image,
                            CampaignBoardMemory("", before_batch, before_frame.image),
                            recommended,
                        ),
                    )
                    if hasattr(board, "templates")
                    else _board_map(board.rank_slots(current_frame.image, recommended), recommended)
                )
                if current is not None:
                    break
            time.sleep(0.4)
        if current is None:
            reason = "count_unverified" if observed_count != len(targets) else "board_unverified"
            return ArrangementOutcome(current_frame, tuple(planned), tuple(sent), False, reason)
        if on_observed_board is not None:
            on_observed_board(current, current_frame.image)
        if current == before_batch:
            return ArrangementOutcome(
                current_frame, tuple(planned), tuple(sent), False, "drag_missed"
            )
        calibrated = True
    unresolved = tuple(
        references[name].name
        for name, position in targets.items()
        if current.get(position) != name
    )
    return ArrangementOutcome(
        current_frame,
        tuple(planned),
        tuple(sent),
        not unresolved,
        "complete" if not unresolved else "final_unverified",
        unresolved,
    )
