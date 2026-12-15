from collections import Counter
from collections.abc import Sequence
from concurrent.futures import CancelledError
from dataclasses import dataclass
from math import prod
from threading import Event

from gametool.features.treasure_hunt.stages import Shape


@dataclass(frozen=True)
class Piece:
    row: int
    col: int
    width: int
    height: int


@dataclass(frozen=True)
class Result:
    total: int
    counts: tuple[int, ...]
    revealed: int = 0

    @property
    def probabilities(self) -> tuple[float, ...]:
        return tuple(count / self.total if self.total else 0.0 for count in self.counts)


def _mask(size: int, piece: Piece) -> int:
    return sum(
        1 << (row * size + col)
        for row in range(piece.row, piece.row + piece.height)
        for col in range(piece.col, piece.col + piece.width)
    )


def _placements(size: int, width: int, height: int) -> list[int]:
    orientations = ((width, height),) if width == height else ((width, height), (height, width))
    return [
        _mask(size, Piece(row, col, w, h))
        for w, h in orientations
        for row in range(size - h + 1)
        for col in range(size - w + 1)
    ]


def solve(
    size: int,
    shapes: Sequence[Shape],
    cells: Sequence[str],
    fixed: Sequence[Piece] = (),
    *,
    cancel: Event | None = None,
    joined: Sequence[tuple[int, int]] = (),
) -> Result:
    if size not in (5, 6, 7) or len(cells) != size * size:
        raise ValueError("Expected a 5×5, 6×6, or 7×7 board")
    conflict = Result(0, (0,) * len(cells))
    remaining: Counter[tuple[int, int]] = Counter()
    for width, height, count in shapes:
        if count > 0:
            remaining[min(width, height), max(width, height)] += count

    empty = hits = 0
    typed_hits: dict[str, int] = {}
    for index, cell in enumerate(cells):
        bit = 1 << index
        if cell == "empty":
            empty |= bit
        elif cell == "hit":
            hits |= bit
        elif cell.startswith("hit:"):
            key = cell[4:]
            hits |= bit
            typed_hits[key] = typed_hits.get(key, 0) | bit
        elif cell != "unknown":
            raise ValueError(f"Invalid cell state: {cell}")

    shape_keys = {f"{w}x{h}" for w, h in remaining}
    if not remaining or typed_hits.keys() - shape_keys:
        return conflict

    def blocked_for(key: str) -> int:
        return empty | sum(mask for name, mask in typed_hits.items() if name != key)

    joins = []
    for a, b in joined:
        if not (0 <= a < len(cells) and 0 <= b < len(cells)):
            raise ValueError("Joined cells are outside the board")
        ar, ac = divmod(a, size)
        br, bc = divmod(b, size)
        if abs(ar - br) + abs(ac - bc) != 1:
            raise ValueError("Joined cells must be adjacent")
        pair = (1 << a) | (1 << b)
        if pair & empty:
            return conflict
        hits |= pair
        joins.append(pair)

    def splits_reveal(mask: int) -> bool:
        return any(mask & pair not in (0, pair) for pair in joins)

    reveal_bounds: dict[int, int] = {}

    def record_reveal(mask: int) -> None:
        for pair in joins:
            if mask & pair == pair:
                reveal_bounds[pair] = reveal_bounds.get(pair, mask) & mask

    def result(total: int, counts: tuple[int, ...]) -> Result:
        revealed = 0
        if total:
            for mask in reveal_bounds.values():
                revealed |= mask
        return Result(total, counts, revealed)

    occupied = 0
    for piece in fixed:
        w, h = sorted((piece.width, piece.height))
        if (
            remaining[w, h] <= 0
            or piece.row < 0
            or piece.col < 0
            or piece.row + piece.height > size
            or piece.col + piece.width > size
        ):
            return conflict
        mask = _mask(size, piece)
        if mask & (occupied | blocked_for(f"{w}x{h}")) or splits_reveal(mask):
            return conflict
        occupied |= mask
        if joins:
            record_reveal(mask)
        remaining[w, h] -= 1

    groups: list[list[int]] = []
    slots = []
    areas = []
    for (w, h), count in sorted(remaining.items(), key=lambda entry: -prod(entry[0])):
        if not count:
            continue
        blocked = occupied | blocked_for(f"{w}x{h}")
        placements = [
            mask
            for mask in _placements(size, w, h)
            if not mask & blocked and (not joins or not splits_reveal(mask))
        ]
        if len(placements) < count:
            return conflict
        slots.extend([len(groups)] * count)
        areas.extend([w * h] * count)
        groups.append(placements)
    if not slots:
        total = int(hits & occupied == hits)
        return result(total, tuple(total * ((occupied >> i) & 1) for i in range(len(cells))))

    suffix_area = [sum(areas[i:]) for i in range(len(areas))]
    tallies = [[0] * len(group) for group in groups]
    last = groups[-1]
    # Each final placement gets a separate integer lane. Adding the selected lanes
    # counts all valid final placements at once without carries between lanes.
    lane_width = prod(len(groups[group]) for group in slots[:-1]).bit_length()
    lanes = [1 << (index * lane_width) for index in range(len(last))]
    all_lanes = sum(lanes)
    covers = [
        sum(lane for lane, mask in zip(lanes, last) if mask & (1 << i)) for i in range(len(cells))
    ]
    compatible = [
        [sum(lane for lane, final in zip(lanes, last) if not mask & final) for mask in group]
        for group in groups
    ]
    last_tallies = 0

    def visit(depth: int, start: int, used: int, candidates: int) -> int:
        nonlocal last_tallies
        if depth <= 2 and cancel is not None and cancel.is_set():
            raise CancelledError
        missing = hits & ~used
        if not candidates or missing.bit_count() > suffix_area[depth]:
            return 0
        if depth == len(slots) - 1:
            candidates &= (all_lanes >> (start * lane_width)) << (start * lane_width)
            while missing and candidates:
                bit = missing & -missing
                candidates &= covers[bit.bit_length() - 1]
                missing ^= bit
            last_tallies += candidates
            return candidates.bit_count()

        group = slots[depth]
        same_group = slots[depth + 1] == group
        total = 0
        for index in range(start, len(groups[group])):
            mask = groups[group][index]
            if mask & used:
                continue
            count = visit(
                depth + 1,
                index + 1 if same_group else 0,
                used | mask,
                candidates & compatible[group][index],
            )
            tallies[group][index] += count
            total += count
        return total

    total = visit(0, 0, occupied, all_lanes)
    lane_mask = (1 << lane_width) - 1
    for index in range(len(last)):
        tallies[-1][index] += (last_tallies >> (index * lane_width)) & lane_mask
    counts = [total * ((occupied >> i) & 1) for i in range(len(cells))]
    for group, tally in zip(groups, tallies):
        for mask, count in zip(group, tally):
            if joins and count:
                record_reveal(mask)
            while mask:
                bit = mask & -mask
                counts[bit.bit_length() - 1] += count
                mask ^= bit
    return result(total, tuple(counts))
