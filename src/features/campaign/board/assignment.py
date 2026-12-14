"""Assign the recommended Tatari families to the whole campaign board at once."""

from __future__ import annotations

from typing import TypedDict

import cv2
import numpy as np
from gametool.features.campaign.deployment.recall import (
    CampaignBoardDetector,
    CampaignSlot,
    DeployedTatari,
    campaign_board_grid,
)


class CampaignAssignmentDiagnostics(TypedDict, total=False):
    assigned: list[tuple[str, tuple[int, int] | None, float]]
    best_per_family: list[tuple[str, tuple[int, int], float]]
    gaps: list[tuple[str, float]]


def _minimum_assignment(cost: np.ndarray) -> tuple[tuple[int, int], ...]:
    """Rectangular Hungarian assignment, with one distinct cell per family."""
    rows, columns = cost.shape
    potential_rows = np.zeros(rows + 1)
    potential_columns = np.zeros(columns + 1)
    selected = np.zeros(columns + 1, dtype=int)
    previous = np.zeros(columns + 1, dtype=int)
    for row in range(1, rows + 1):
        selected[0] = row
        column = 0
        minimum = np.full(columns + 1, np.inf)
        visited = np.zeros(columns + 1, dtype=bool)
        while True:
            visited[column] = True
            active_row = selected[column]
            delta = np.inf
            next_column = 0
            for candidate in range(1, columns + 1):
                if visited[candidate]:
                    continue
                reduced = (
                    cost[active_row - 1, candidate - 1]
                    - potential_rows[active_row]
                    - potential_columns[candidate]
                )
                if reduced < minimum[candidate]:
                    minimum[candidate] = reduced
                    previous[candidate] = column
                if minimum[candidate] < delta:
                    delta = minimum[candidate]
                    next_column = candidate
            for candidate in range(columns + 1):
                if visited[candidate]:
                    potential_rows[selected[candidate]] += delta
                    potential_columns[candidate] -= delta
                else:
                    minimum[candidate] -= delta
            column = next_column
            if selected[column] == 0:
                break
        while True:
            next_column = previous[column]
            selected[column] = selected[next_column]
            column = next_column
            if column == 0:
                break
    return tuple((selected[column] - 1, column - 1) for column in range(1, columns + 1) if selected[column])


def _strengthen_weak_cells(
    image: np.ndarray,
    board: CampaignBoardDetector,
    names: list[str],
    positions: list[tuple[int, int]],
    matrix: np.ndarray,
    assignment: tuple[tuple[int, int], ...],
    precise_compact: bool,
) -> None:
    weak = {
        row if precise_compact else column
        for row, column in assignment
        if column < len(positions) and matrix[row, column] < 0.55
    }
    if not weak:
        return
    grid = campaign_board_grid(image)
    sift = cv2.SIFT_create(nfeatures=200, contrastThreshold=0.01, edgeThreshold=5)  # type: ignore[attr-defined]
    matcher = cv2.BFMatcher()
    cached = getattr(board, "_assignment_features", None)
    if cached is None:
        cached = {}
        board._assignment_features = cached
    unseen = set(names) - cached.keys()
    if unseen:
        for family in unseen:
            cached[family] = []
        seen: set[str] = set()
        for tatari, _, _, _, _ in board.templates:
            family = tatari.family.casefold()
            if family not in unseen or tatari.name in seen:
                continue
            seen.add(tatari.name)
            sprite = cv2.imread(str(tatari.image_path), cv2.IMREAD_UNCHANGED)
            if sprite is None or sprite.shape[2] != 4:
                continue
            color = cv2.resize(sprite[:, :, :3], (280, 260))
            mask = np.uint8(cv2.resize(sprite[:, :, 3], (280, 260)) > 128) * 255
            _, descriptors = sift.detectAndCompute(color, mask)
            if descriptors is not None and len(descriptors) >= 2:
                cached[family].append(descriptors)
    for column in (range(len(positions)) if precise_compact else weak):
        row, cell = positions[column]
        center = grid.center(row, cell)
        if precise_compact and row == 1 and board._badge_pixels(image, center) == 0:
            continue
        center_x, center_y = center.x, center.y
        portrait = (
            image[center_y - 24 : center_y + 24, center_x - 24 : center_x + 24]
            if precise_compact
            else image[center_y - 35 : center_y + 31, center_x - 34 : center_x + 36]
        )
        _, observed = sift.detectAndCompute(cv2.resize(portrait, (280, 260)), None)
        if observed is None or len(observed) < (10 if precise_compact else 2):
            continue
        for index in (weak if precise_compact else range(len(names))):
            family = names[index]
            good = 0
            for descriptors in cached.get(family, ()):
                pairs = matcher.knnMatch(descriptors, observed, k=2)
                good = max(
                    good,
                    (len({first.trainIdx for first, second in pairs
                          if first.distance < 0.75 * second.distance})
                     if precise_compact else
                     sum(first.distance < 0.75 * second.distance
                         for first, second in pairs)),
                )
            if good >= 12:
                if precise_compact:
                    matrix[index, column] = max(
                        matrix[index, column], 0.25 + 0.02 * min(good, 20)
                    )
                else:
                    matrix[index, column] += 0.01 * min(good, 40)


def assign_families(
    image: np.ndarray,
    board: CampaignBoardDetector,
    families: set[str],
    diagnostics: CampaignAssignmentDiagnostics | None = None,
    *,
    count: int | None = None,
    anchors: dict[tuple[int, int], str] | None = None,
    preferred_names: set[str] | None = None,
    badge_threshold: int = 50,
    fallback_to_all: bool = True,
    candidate_positions: set[tuple[int, int]] | None = None,
) -> dict[tuple[int, int], str] | None:
    """Use global uniqueness to resolve overlapping sprites and tier variants."""
    if image.shape[:2] != (960, 540) or not 1 <= len(families) <= 15:
        return None
    names = sorted(family.casefold() for family in families)
    grid = campaign_board_grid(image)
    count = len(names) if count is None else count
    precise_compact = grid.compact and count == len(names)
    if not 1 <= count <= len(names):
        return None
    anchors = anchors or {}
    templates = (
        [template for template in board.templates if template[0].name.casefold() in preferred_names]
        if preferred_names
        else board.templates
    )
    if preferred_names and {template[0].family.casefold() for template in templates} != set(names):
        if not fallback_to_all:
            return None
        return assign_families(
            image, board, families, diagnostics,
            count=count, anchors=anchors, badge_threshold=badge_threshold,
        )

    def unverified() -> dict[tuple[int, int], str] | None:
        if preferred_names and fallback_to_all:
            return assign_families(
                image, board, families, diagnostics,
                count=count, anchors=anchors, badge_threshold=badge_threshold,
            )
        return None
    if (
        len(set(anchors.values())) != len(anchors)
        or not set(anchors.values()) <= set(names)
        or any(not (1 <= row <= 5 and 1 <= column <= 5) for row, column in anchors)
    ):
        return None
    occupied = [
        (row, column)
        for row in range(1, 6)
        for column in range(1, 6)
        if board._badge_pixels(image, grid.center(row, column)) >= badge_threshold
    ]
    if len(occupied) > count + 2 or (
        len(occupied) < count - 2
        and len(anchors) < count - 3
        and (
            candidate_positions is None
            or len(candidate_positions) != count
            or not set(occupied) <= candidate_positions
        )
    ):
        return None
    if (
        candidate_positions is not None
        and len(candidate_positions) == count
        and set(occupied) <= candidate_positions
        and set(anchors) <= candidate_positions
        and all(1 <= row <= 5 and 1 <= column <= 5 for row, column in candidate_positions)
    ):
        positions = sorted(candidate_positions)
    elif len(occupied) == count and all(position in occupied for position in anchors):
        positions = occupied
    else:
        positions = [(row, column) for row in range(1, 6) for column in range(1, 6)]
    matrix = np.zeros((len(names), len(positions) + len(names) - count), dtype=float)
    if count < len(names):
        matrix[:, len(positions) :] = 10
    index = {name: row for row, name in enumerate(names)}
    for column, (row, cell) in enumerate(positions):
        center = grid.center(row, cell)
        badge_pixels = board._badge_pixels(image, center)
        if precise_compact and row == 1 and badge_pixels == 0 and (row, cell) not in anchors:
            matrix[:, column] = -10
            continue
        color_crop = image[center.y - 35 : center.y + 35, center.x - 30 : center.x + 30]
        color_hsv = cv2.cvtColor(color_crop, cv2.COLOR_BGR2HSV)
        vivid = (color_hsv[:, :, 1] > 70) & (color_hsv[:, :, 2] > 80)
        orange = np.count_nonzero(vivid & (color_hsv[:, :, 0] < 25))
        blue = np.count_nonzero(
            vivid & (color_hsv[:, :, 0] >= 80) & (color_hsv[:, :, 0] < 140)
        )
        orange_ratio = int(orange) / max(int(orange + blue), 1)
        radius = 40 if precise_compact else 60
        portrait = image[
            max(0, center.y - radius) : center.y + radius,
            max(0, center.x - radius) : center.x + radius,
        ]
        for tatari, _, color, mask, _ in templates:
            family = tatari.family.casefold()
            if family not in index or any(
                size > limit for size, limit in zip(color.shape[:2], portrait.shape[:2])
            ):
                continue
            response = cv2.matchTemplate(portrait, color, cv2.TM_CCOEFF_NORMED, mask=mask)
            score = float(np.nanmax(np.nan_to_num(response, nan=-1.0, posinf=-1.0, neginf=-1.0)))
            if orange + blue >= 100:
                score -= 0.25 * abs(
                    orange_ratio - board.color_ratios[tatari.name.casefold()]
                )
            matrix[index[family], column] = max(matrix[index[family], column], score)
        if (row, cell) not in occupied:
            matrix[:, column] -= 0.25
    for position, family in anchors.items():
        row = index[family]
        column = positions.index(position)
        score = matrix[row, column]
        matrix[:, column] = -10
        matrix[row, :] = -10
        matrix[row, column] = max(score, 0.5)
    assignment = _minimum_assignment(-matrix)
    _strengthen_weak_cells(image, board, names, positions, matrix, assignment, precise_compact)
    assignment = _minimum_assignment(-matrix)
    if len(assignment) != len(names):
        return unverified()
    if diagnostics is not None:
        diagnostics["assigned"] = [
            (names[row], positions[column] if column < len(positions) else None,
             round(float(matrix[row, column]), 3))
            for row, column in assignment
        ]
        diagnostics["best_per_family"] = [
            (name, positions[int(np.argmax(matrix[row, :len(positions)]))],
             round(float(np.max(matrix[row, :len(positions)])), 3))
            for row, name in enumerate(names)
        ]
    if len(positions) != count and any(
        matrix[row, column] < (0.2 if grid.intermediate else 0.26)
        for row, column in assignment if column < len(positions)
    ):
        return unverified()
    best_score = sum(matrix[row, column] for row, column in assignment)
    gaps: list[tuple[str, float]] = []
    for row, column in assignment:
        if column >= len(positions):
            continue
        if anchors.get(positions[column]) == names[row]:
            continue
        alternative = matrix.copy()
        alternative[row, column] = -10
        second = _minimum_assignment(-alternative)
        gaps.append(
            (
                names[row],
                float(best_score - sum(matrix[a, b] for a, b in second)),
            )
        )
    if diagnostics is not None:
        diagnostics["gaps"] = sorted((name, round(gap, 3)) for name, gap in gaps)
    if any(gap < (0.05 if preferred_names else 0.02) for _, gap in gaps):
        return unverified()
    return {positions[column]: names[row] for row, column in assignment if column < len(positions)}


def verified_recommended_inventory(
    image: np.ndarray,
    board: CampaignBoardDetector,
    families: set[str],
    preferred_names: set[str],
    count: int | None,
) -> dict[tuple[int, int], str] | None:
    """Accept a recommended team only when every occupied cell has a distinct clear match."""
    if (
        image.shape[:2] != (960, 540)
        or count is None
        or not hasattr(board, "templates")
        or not hasattr(board, "_badge_pixels")
    ):
        return None
    grid = campaign_board_grid(image)
    occupied = {
        (row, column)
        for row in range(1, 6)
        for column in range(1, 6)
        if board._badge_pixels(image, grid.center(row, column)) >= 40
    }
    if len(occupied) != count:
        return None

    def confident(
        assigned: dict[tuple[int, int], str] | None,
        diagnostics: CampaignAssignmentDiagnostics,
    ) -> bool:
        scores = [score for _, position, score in diagnostics.get("assigned", ()) if position]
        gaps = diagnostics.get("gaps", ())
        return (
            assigned is not None
            and set(assigned) == occupied
            and len(scores) == count
            and len(gaps) == count
            and all(score >= 0.32 for score in scores)
            and all(gap >= 0.1 for _, gap in gaps)
        )

    diagnostics: CampaignAssignmentDiagnostics = {}
    assigned = assign_families(
        image, board, families, diagnostics,
        count=count, preferred_names=preferred_names, badge_threshold=40,
        fallback_to_all=False,
    )
    if confident(assigned, diagnostics):
        return assigned
    weak = {
        family
        for family, position, score in diagnostics.get("assigned", ())
        if position is not None and score < 0.32
    } | {family for family, gap in diagnostics.get("gaps", ()) if gap < 0.1}
    if weak:
        expanded_names = preferred_names | {
            tatari.name.casefold()
            for tatari, _, _, _, _ in board.templates
            if tatari.family.casefold() in weak
        }
        if expanded_names != preferred_names:
            diagnostics = {}
            assigned = assign_families(
                image, board, families, diagnostics,
                count=count, preferred_names=expanded_names, badge_threshold=40,
                fallback_to_all=False,
            )
            if confident(assigned, diagnostics):
                return assigned
    diagnostics = {}
    assigned = assign_families(image, board, families, diagnostics, count=count, badge_threshold=40)
    return assigned if confident(assigned, diagnostics) else None


def campaign_board_candidate_positions(
    image: np.ndarray, board: CampaignBoardDetector
) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    """Find occupied cells from badges and portrait texture."""
    grid = campaign_board_grid(image)
    visible = {
        (row, column)
        for row in range(1, 6)
        for column in range(1, 6)
        if board._badge_pixels(image, grid.center(row, column)) >= 40
    }
    hidden = set()
    for row in range(1, 6):
        for column in range(1, 6):
            if (row, column) in visible:
                continue
            center = grid.center(row, column)
            portrait = image[center.y - 25 : center.y + 25, center.x - 25 : center.x + 25]
            gray = cv2.cvtColor(portrait, cv2.COLOR_BGR2GRAY)
            if float(np.std(gray)) > 35 and cv2.countNonZero(cv2.Canny(gray, 60, 120)) > 250:
                hidden.add((row, column))
    return visible, hidden


def verified_partial_recommended_inventory(
    image: np.ndarray,
    board: CampaignBoardDetector,
    families: set[str],
    preferred_names: set[str],
    count: int | None,
) -> dict[tuple[int, int], str] | None:
    """Verify a recommended team when a few deployment badges are hidden."""
    if (
        image.shape[:2] != (960, 540)
        or count is None
        or not 0 < count <= len(families)
        or not hasattr(board, "templates")
        or not hasattr(board, "_badge_pixels")
    ):
        return None
    visible, hidden = campaign_board_candidate_positions(image, board)
    if not visible or not 0 <= count - len(visible) <= 3:
        return None

    def verify(candidate_positions: set[tuple[int, int]] | None) -> dict[tuple[int, int], str] | None:
        diagnostics: CampaignAssignmentDiagnostics = {}
        assigned = assign_families(
            image, board, families, diagnostics,
            count=count, preferred_names=preferred_names, badge_threshold=40,
            fallback_to_all=False, candidate_positions=candidate_positions,
        )
        scores = [score for _, position, score in diagnostics.get("assigned", ()) if position]
        gaps = dict(diagnostics.get("gaps", ()))
        weak = [
            family
            for family, position, score in diagnostics.get("assigned", ())
            if position and score < 0.32
        ]
        if (
            assigned is None
            or len(assigned) != count
            or not visible <= assigned.keys()
            or len(scores) != count
            or len(gaps) != count
            or any(
                score < (
                    0.2 if count == len(families) and candidate_positions is not None
                    else 0.32 if candidate_positions is not None else 0.4
                )
                for score in scores
            )
            or (
                weak and (
                    count != len(families)
                    or len(weak) > 1
                    or any(gaps[family] < 0.2 for family in weak)
                )
            )
            or any(gap < 0.1 for gap in gaps.values())
        ):
            return None
        return assigned

    if len(visible | hidden) == count:
        assigned = verify(visible | hidden)
        if assigned is not None:
            return assigned
    return verify(None)


def verified_campaign_inventory(
    image: np.ndarray,
    board: CampaignBoardDetector,
    families: set[str],
    preferred_names: set[str],
    count: int | None,
) -> dict[tuple[int, int], str] | None:
    """Reuse a verified board when only the roster or other UI outside it changes."""
    if image.shape[:2] != (960, 540) or count is None:
        return None
    board_image = campaign_board_grid(image).board_rect.crop(image)
    key = (frozenset(families), frozenset(preferred_names), count)
    cache: tuple[
        tuple[frozenset[str], frozenset[str], int],
        np.ndarray,
        dict[tuple[int, int], str],
    ] | None = getattr(board, "_verified_inventory_cache", None)
    if cache is not None and cache[0] == key and np.array_equal(cache[1], board_image):
        return cache[2].copy()
    assigned = verified_recommended_inventory(image, board, families, preferred_names, count)
    if assigned is None:
        assigned = verified_partial_recommended_inventory(
            image, board, families, preferred_names, count
        )
    if assigned is not None:
        board._verified_inventory_cache = (key, board_image.copy(), assigned.copy())
    return assigned


def suppress_recall_for_complete_board(
    image: np.ndarray,
    board: CampaignBoardDetector,
    families: set[str],
    count: int | None,
    candidates: tuple[tuple[CampaignSlot, DeployedTatari], ...],
    *,
    from_verified_memory: bool = False,
) -> tuple[tuple[CampaignSlot, DeployedTatari], ...]:
    """Trust a verified prior board; otherwise guard against false sprite matches."""
    if not from_verified_memory and count == len(families) and candidates:
        current = assign_families(image, board, families)
        if current is not None and set(current.values()) == families:
            return ()
    return candidates
