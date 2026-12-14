"""Reuse a verified campaign board across stages when its sprites have not moved."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from gametool.core import Rect
from gametool.features.campaign.board.assignment import (
    CampaignAssignmentDiagnostics,
    assign_families,
    campaign_board_candidate_positions,
)
from gametool.features.campaign.deployment.recall import (
    CampaignBoardDetector,
    CampaignSlot,
    DeployedTatari,
    campaign_board_grid,
)
from gametool.features.campaign.formations import FormationLookup
from gametool.features.campaign.runtime import CampaignRuntime


@dataclass(frozen=True, slots=True)
class CampaignBoardMemory:
    stage: str
    positions: dict[tuple[int, int], str]
    image: np.ndarray


def verified_retained_positions(
    image: np.ndarray,
    memory: CampaignBoardMemory | None,
    recommended: set[str],
) -> dict[tuple[int, int], str]:
    """Keep identities whose sprite still matches the same cell in a saved board."""
    if memory is None or memory.image.shape[:2] != image.shape[:2]:
        return {}
    old_grid = campaign_board_grid(memory.image)
    new_grid = campaign_board_grid(image)
    retained: dict[tuple[int, int], str] = {}
    for position, family in memory.positions.items():
        if family not in recommended:
            continue
        old_center = old_grid.center(*position)
        new_center = new_grid.center(*position)
        if (new_grid.compact and position[0] == 1
                and CampaignBoardDetector._badge_pixels(image, new_center) == 0):
            continue
        old_radius = 18 if old_grid.compact else 24
        new_radius = 18 if new_grid.compact else 24
        old = memory.image[
            old_center.y - old_radius : old_center.y + old_radius + 2,
            old_center.x - old_radius : old_center.x + old_radius + 2,
        ]
        new = image[
            new_center.y - new_radius : new_center.y + new_radius + 2,
            new_center.x - new_radius : new_center.x + new_radius + 2,
        ]
        if old.shape != new.shape:
            new = cv2.resize(new, (old.shape[1], old.shape[0]))
        if float(cv2.matchTemplate(new, old, cv2.TM_CCOEFF_NORMED)[0, 0]) >= 0.35:
            retained[position] = family
    return retained


def infer_inventory_from_board_memory(
    memory: CampaignBoardMemory | None,
    slots: tuple[CampaignSlot, ...],
    recommended: set[str],
    count: int | None,
) -> set[str] | None:
    """Recover a partial team from the previous verified team and clear new sprites."""
    if memory is None or count is None:
        return None
    retained = set(memory.positions.values()) & recommended
    recognized_old = {
        slot.candidates[0].tatari.family.casefold()
        for slot in slots
        if slot.badge_pixels >= 50
        and slot.candidates
        and slot.candidates[0].score >= 0.35
    } & retained
    if len(recognized_old) < len(retained) - 2:
        return None
    added = {
        slot.candidates[0].tatari.family.casefold()
        for slot in slots
        if slot.badge_pixels >= 50
        and slot.candidates
        and slot.candidates[0].tatari.family.casefold() in recommended - retained
        and slot.candidates[0].score >= 0.5
        and (
            len(slot.candidates) == 1
            or slot.candidates[0].score - slot.candidates[1].score >= 0.08
        )
    }
    inventory = (retained if len(retained) + len(added) <= count else recognized_old) | added
    return inventory if len(inventory) == count else None


def infer_inventory_from_prior_board(
    memory: CampaignBoardMemory | None,
    image: np.ndarray,
    board: CampaignBoardDetector,
    recommended: set[str],
    preferred_names: set[str],
    count: int | None,
) -> set[str] | None:
    """Use a prior verified team when clear current sprites confirm all but two members."""
    if memory is None or count is None or image.shape[:2] != (960, 540):
        return None
    previous = set(memory.positions.values())
    retained = previous & recommended
    if (
        len(previous) != len(memory.positions)
        or len(previous) - count > 2
        or len(retained) != count
    ):
        return None
    visible, hidden = campaign_board_candidate_positions(image, board)
    if not visible or not 0 <= count - len(visible) <= 2 or len(visible | hidden) != count:
        return None
    diagnostics: CampaignAssignmentDiagnostics = {}
    assign_families(
        image, board, recommended, diagnostics,
        count=count, preferred_names=preferred_names, badge_threshold=40,
        fallback_to_all=False, candidate_positions=visible | hidden,
    )
    assigned = diagnostics.get("assigned", ())
    gaps = dict(diagnostics.get("gaps", ()))
    if (
        sum(position is not None for _, position, _ in assigned) != count
        or len(gaps) != count
    ):
        return None
    clear = {
        (position, family)
        for family, position, score in assigned
        if position is not None and score >= 0.32 and gaps.get(family, 0) >= 0.05
    }
    return (
        retained
        if len(clear) >= count - 2
        and visible <= {position for position, _ in clear}
        and {family for _, family in clear} <= retained
        else None
    )


def save_board_memory(
    output: Path, serial: str, stage: str, lookup: FormationLookup, image: np.ndarray
) -> None:
    save_observed_board_memory(
        output,
        serial,
        stage,
        {(placement.row, placement.column): placement.tatari.family.casefold()
         for placement in lookup.positions},
        image,
    )


def save_observed_board_memory(
    output: Path,
    serial: str,
    stage: str,
    positions: dict[tuple[int, int], str],
    image: np.ndarray,
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    frame_path = output / "board_state.png"
    if not cv2.imwrite(str(frame_path), image):
        raise OSError(f"Could not save campaign board state: {frame_path}")
    data = {
        "serial": serial,
        "stage": stage,
        "positions": [[row, column, family] for (row, column), family in positions.items()],
    }
    draft = output / "board_state.json.tmp"
    draft.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    draft.replace(output / "board_state.json")


def load_board_memory(
    output: Path, serial: str, runtime: CampaignRuntime, stage: str | None = None
) -> CampaignBoardMemory | None:
    state_path = output / "board_state.json"
    if state_path.is_file():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if data.get("serial") != serial:
                return None
            positions = {
                (int(row), int(column)): str(family)
                for row, column, family in data["positions"]
            }
            image = cv2.imread(str(output / "board_state.png"))
            if (image is not None and image.shape[:2] == (960, 540)
                    and (stage is None or data["stage"] == stage)):
                return CampaignBoardMemory(str(data["stage"]), positions, image)
        except (KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
            return None
    snapshots = [output / "deployment_after.png", output / "arrangement_after.png"]
    snapshots.extend(sorted(output.glob("diagnosis_*.png"), reverse=True)[:3])
    for snapshot in snapshots:
        previous = cv2.imread(str(snapshot))
        if previous is None or previous.shape[:2] != (960, 540):
            continue
        stage_code = runtime.stage.read(previous)
        if stage_code is None:
            continue
        observed_stage = f"{stage_code[0]}-{stage_code[1]}"
        if stage is not None and observed_stage != stage:
            continue
        lookup = runtime.formation(observed_stage)
        if lookup.formation is None or runtime.count.read(previous) != len(lookup.positions):
            continue
        families = {placement.tatari.family.casefold() for placement in lookup.positions}
        observed = assign_families(previous, runtime.board, families)
        if observed is None or set(observed.values()) != families:
            continue
        save_observed_board_memory(output, serial, observed_stage, observed, previous)
        return CampaignBoardMemory(observed_stage, observed, previous)
    return None


def rank_from_board_memory(
    image: np.ndarray,
    count: int | None,
    memory: CampaignBoardMemory | None,
    runtime: CampaignRuntime,
) -> tuple[CampaignSlot, ...] | None:
    if (
        memory is None
        or image.shape[:2] != (960, 540)
        or count is None
        or not 0 < count <= len(memory.positions)
    ):
        return None
    scored: list[tuple[float, tuple[int, int], str]] = []
    old_grid = campaign_board_grid(memory.image)
    new_grid = campaign_board_grid(image)
    for position, family in memory.positions.items():
        row, column = position
        old_center = old_grid.center(row, column)
        new_center = new_grid.center(row, column)
        if (new_grid.compact and row == 1
                and CampaignBoardDetector._badge_pixels(image, new_center) == 0):
            continue
        old_radius = 18 if old_grid.compact else 24
        new_radius = 18 if new_grid.compact else 24
        old = memory.image[
            old_center.y - old_radius : old_center.y + old_radius + 2,
            old_center.x - old_radius : old_center.x + old_radius + 2,
        ]
        new = image[
            new_center.y - new_radius : new_center.y + new_radius + 2,
            new_center.x - new_radius : new_center.x + new_radius + 2,
        ]
        if old.shape != new.shape:
            new = cv2.resize(new, (old.shape[1], old.shape[0]))
        score = float(cv2.matchTemplate(new, old, cv2.TM_CCOEFF_NORMED)[0, 0])
        scored.append((score, position, family))
    scored.sort(reverse=True)
    if len(scored) >= count and scored[count - 1][0] >= 0.24 and (
        count == len(scored) or scored[count - 1][0] - scored[count][0] >= 0.05
    ):
        retained = {position: family for _, position, family in scored[:count]}
    else:
        diagnostics: CampaignAssignmentDiagnostics = {}
        assigned = assign_families(
            image, runtime.board, set(memory.positions.values()), diagnostics, count=count
        )
        if (
            assigned is None
            or len(assigned) != count
            or any(gap < 0.1 for _, gap in diagnostics.get("gaps", ()))
        ):
            return None
        retained = assigned
    references = {
        family: next(
            (item for item in runtime.catalog.entries if item.family.casefold() == family),
            None,
        )
        for family in retained.values()
    }
    if any(reference is None for reference in references.values()):
        return None
    slots: list[CampaignSlot] = []
    for row in range(1, 6):
        for column in range(1, 6):
            slot_family = retained.get((row, column))
            if slot_family is None:
                slots.append(CampaignSlot(row, column, (), 0))
                continue
            center = new_grid.center(row, column)
            x, y = center.x, center.y
            reference = references[slot_family]
            assert reference is not None
            slots.append(
                CampaignSlot(
                    row,
                    column,
                    (DeployedTatari(reference, 0.9, Rect(x - 20, y - 20, 40, 40)),),
                    100,
                )
            )
    return tuple(slots)
