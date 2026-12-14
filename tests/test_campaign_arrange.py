from collections import deque
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from gametool.core import Frame, Point, Rect
from gametool.features.campaign.deployment import arrange as campaign_arrange
from gametool.features.campaign.deployment.arrange import plan_empty_moves, plan_swaps
from gametool.features.campaign.deployment.recall import CampaignSlot, DeployedTatari
from gametool.features.campaign.formations import (
    BundledFormationProvider,
    CampaignFormation,
    FormationLookup,
)
from gametool.features.campaign.runtime import CampaignRuntime
from gametool.tatari_assets import TatariCatalog


def test_campaign_arrangement_accepts_complete_board_on_orange_chapter():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_38-10_orange_board.jpg"))
    assert image is not None
    rows = [[None] * 5 for _ in range(5)]
    placements = {
        (1, 2): "Serrabloom",
        (2, 1): "Dreadclaw",
        (2, 2): "Cheerspring",
        (2, 3): "Voltverine",
        (2, 5): "Blitzmane",
        (3, 1): "Zapantler",
        (3, 3): "Hyphoria",
        (3, 4): "Charflutter",
        (3, 5): "Sonarbat",
        (4, 1): "Solaflora",
        (4, 3): "Clangnaga",
        (4, 5): "Clucky",
        (5, 2): "Azurion",
        (5, 3): "Waveflutter",
        (5, 4): "Tideon",
    }
    for (row, column), name in placements.items():
        found = runtime.catalog.find_name(name)
        assert len(found) == 1
        rows[row - 1][column - 1] = found[0]
    lookup = FormationLookup(
        CampaignFormation(38, (10,), "Lv.800", "fixture", tuple(tuple(row) for row in rows)),
        "fixture",
        (),
    )
    frame = Frame(image, 0.0, 1)

    class Source:
        def latest(self):
            return frame

    class Controller:
        def swipe(self, *args):
            raise AssertionError("Verified board must not be rearranged")

    assert runtime.count.read(image) == 15
    assert runtime.board._badge_pixels(image, Point(160, 270)) == 0
    outcome = campaign_arrange.arrange_formation(
        frame, lookup, Source(), Controller(), runtime.board, runtime.count.read
    )

    assert outcome.verified
    assert outcome.reason == "complete"
    assert outcome.sent == ()


def _minimum_swaps(start: tuple[str | None, ...], target: tuple[str | None, ...]) -> int:
    goal = tuple((index, name) for index, name in enumerate(target) if name is not None)
    pending = deque([(start, 0)])
    seen = {start}
    while pending:
        state, distance = pending.popleft()
        if all(state[index] == name for index, name in goal):
            return distance
        for left in range(len(state)):
            for right in range(left + 1, len(state)):
                changed = list(state)
                changed[left], changed[right] = changed[right], changed[left]
                next_state = tuple(changed)
                if next_state not in seen:
                    seen.add(next_state)
                    pending.append((next_state, distance + 1))
    raise AssertionError("No swap sequence reaches the target")


def test_campaign_swap_planner_uses_two_drags_for_three_unit_cycle():
    current = {(3, 1): "B", (3, 2): "C", (3, 3): "A"}
    targets = {"A": (3, 1), "B": (3, 2), "C": (3, 3)}

    swaps = plan_swaps(current, targets)

    assert len(swaps) == 2
    assert swaps[0].displaced is not None
    assert swaps[0].source != swaps[0].target


def test_campaign_swap_planner_resolves_empty_target_chain():
    current = {(3, 1): "A", (3, 2): "B"}
    targets = {"A": (3, 2), "B": (3, 3)}

    swaps = plan_swaps(current, targets)

    assert len(swaps) == 2
    assert swaps[0].displaced is not None
    assert swaps[1].displaced is None


def test_campaign_swap_planner_is_minimal_for_small_boards():
    positions = ((3, 1), (3, 2), (3, 3), (3, 4))
    target = ("A", "B", "C", None)
    targets = {name: positions[index] for index, name in enumerate(target) if name is not None}
    for start in permutations(target):
        current = {positions[index]: name for index, name in enumerate(start) if name is not None}
        state = dict(current)
        swaps = plan_swaps(current, targets)
        for swap in swaps:
            assert state[swap.source] == swap.name
            assert state.get(swap.target) == swap.displaced
            state[swap.target] = state.pop(swap.source)
            if swap.displaced is not None:
                state[swap.source] = swap.displaced
        assert all(state[position] == name for name, position in targets.items())
        assert len(swaps) == _minimum_swaps(start, target)


def test_campaign_swap_planner_rejects_invalid_inventory():
    assert plan_swaps({(3, 1): "A"}, {"A": (3, 1)}) == ()
    with pytest.raises(ValueError):
        plan_swaps({(3, 1): "A", (3, 2): "A"}, {"A": (3, 1)})
    with pytest.raises(ValueError):
        plan_swaps({(3, 1): "A"}, {"B": (3, 1)})


def test_campaign_empty_planner_never_drops_on_an_occupied_cell():
    current = {(3, 1): "B", (3, 2): "C", (3, 3): "A"}
    targets = {"A": (3, 1), "B": (3, 2), "C": (3, 3)}
    moves = plan_empty_moves(current, targets)
    state = dict(current)
    for move in moves:
        assert state[move.source] == move.name
        assert move.target not in state
        state[move.target] = state.pop(move.source)
        assert move.displaced is None
    assert all(state[position] == name for name, position in targets.items())


def test_campaign_empty_planner_drags_directly_to_nearby_empty_target():
    moves = plan_empty_moves(
        {(1, 4): "punchimp"},
        {"punchimp": (2, 2)},
    )

    assert len(moves) == 1
    assert moves[0].source == (1, 4)
    assert moves[0].target == (2, 2)


def test_campaign_predicted_batch_is_valid_without_intermediate_captures():
    current = {(3, 1): "B", (3, 2): "C", (3, 3): "A"}
    targets = {"A": (3, 1), "B": (3, 2), "C": (3, 3)}
    batch = plan_empty_moves(current, targets)[:7]
    assert batch
    state = current.copy()
    for move in batch:
        assert state[move.source] == move.name
        assert move.target not in state
        state[move.target] = state.pop(move.source)


def _arrangement_game(count: int = 15, fail_first_drag: bool = False, variant: bool = False):
    assets = Path(__file__).resolve().parents[1] / "assets"
    catalog = TatariCatalog(assets)
    formation = BundledFormationProvider(assets, catalog).get(35, 35)
    assert formation is not None
    lookup = FormationLookup(formation, "test", ())
    references = {
        placement.tatari.name: (
            catalog.get(placement.tatari.family, 1) if variant else placement.tatari
        )
        for placement in lookup.positions
    }
    assert all(reference is not None for reference in references.values())
    current = {
        (placement.row, placement.column): placement.tatari.name for placement in lookup.positions
    }
    positions = list(current)[:3]
    current[positions[0]], current[positions[1]], current[positions[2]] = (
        current[positions[2]],
        current[positions[0]],
        current[positions[1]],
    )
    frame = Frame(np.zeros((960, 540, 3), np.uint8), 0, 1)

    class Board:
        scans = 0

        def rank_slots(self, image, recommended):
            self.scans += 1
            return tuple(
                self.identify_slot(image, row, column, "")
                for row in range(1, 6)
                for column in range(1, 6)
            )

        def identify_slot(self, image, row, column, element):
            name = current.get((row, column))
            if name is None:
                return CampaignSlot(row, column, (), 0)
            return CampaignSlot(
                row, column, (DeployedTatari(references[name], 0.9, Rect(0, 0, 20, 20)),), 100
            )

    class Source:
        captures = 0

        def latest(self):
            self.captures += 1
            return Frame(frame.image, self.captures, self.captures + 1)

    class Controller:
        drags: list[tuple[Point, Point]]

        def __init__(self):
            self.drags = []

        def swipe(self, start, end, duration_ms):
            self.drags.append((start, end))
            if fail_first_drag and len(self.drags) <= 2:
                return
            source = (round((start.y - 244) / 58) + 1, round((start.x - 150) / 60) + 1)
            target = (round((end.y - 244) / 58) + 1, round((end.x - 150) / 60) + 1)
            if source not in current:
                return
            displaced = current.get(target)
            current[target] = current.pop(source)
            if displaced is not None:
                current[source] = displaced

    return lookup, frame, Board(), Source(), Controller(), current, count


def test_campaign_arrangement_requires_complete_confident_inventory():
    lookup, frame, board, source, controller, _, _ = _arrangement_game()
    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: 12
    )
    assert outcome.reason == "incomplete"
    assert controller.drags == []
    assert source.captures == 0


def test_campaign_arrangement_verifies_stage_35_61_intermediate_board_without_dragging():
    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-61_top_title.png"))
    assert image is not None
    runtime = CampaignRuntime(root / "assets")
    names = (
        (None, None, None, None, None),
        ("Blitzmane", "Rockwu", "Serrabloom", "Clangnaga", "Voltverine"),
        ("Zapantler", "Charflutter", "Hyphoria", "Cheerspring", "Frostique"),
        ("Clucky", "Azurion", "Waveflutter", "Tideon", None),
        (None, None, None, "Silversear", None),
    )
    lookup = FormationLookup(
        CampaignFormation(
            35, (61,), "Lv.768", "test",
            tuple(tuple(runtime.catalog.find_name(name)[0] if name else None for name in row)
                  for row in names),
        ),
        "test", (),
    )

    class Controller:
        def swipe(self, *args):
            pytest.fail("Already arranged board should not be dragged")

    class Source:
        def latest(self):
            pytest.fail("Already arranged board should not need another screenshot")

    outcome = campaign_arrange.arrange_formation(
        Frame(image, 0, 1), lookup, Source(), Controller(), runtime.board, lambda image: 15
    )

    assert outcome.verified
    assert outcome.reason == "complete"
    assert not outcome.planned


def test_campaign_arrangement_rechecks_false_cluckeroo_move_before_swiping():
    from gametool.features.campaign.board.assignment import verified_campaign_inventory

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_37-15_false_cluckeroo_move.png"))
    assert image is not None
    runtime = CampaignRuntime(root / "assets")
    names = (
        (None, None, None, None, None),
        (None, None, "Hellhound", None, None),
        ("Rockwu", "Serrabloom", "Silversear", "Stoodbeak", None),
        ("Clucky", "Cheerspring", "Hyphoria", "Charflutter", "Frostique"),
        ("Clangnaga", "Chronerva", "Azurion", "Waveflutter", "Tideon"),
    )
    lookup = FormationLookup(
        CampaignFormation(
            37, (15,), "Lv.796", "test",
            tuple(tuple(runtime.catalog.find_name(name)[0] if name else None for name in row)
                  for row in names),
        ),
        "test", (),
    )
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    preferred_names = {placement.tatari.name.casefold() for placement in lookup.positions}
    scanned = verified_campaign_inventory(image, runtime.board, families, preferred_names, 15)
    assert scanned is not None
    assert scanned[(2, 4)] == "clucky"
    assert (4, 1) not in scanned

    class Controller:
        def swipe(self, *args):
            pytest.fail("False Cluckeroo move should not be sent")

    class Source:
        def latest(self):
            pytest.fail("Already arranged board should not need another screenshot")

    outcome = campaign_arrange.arrange_formation(
        Frame(image, 0, 1), lookup, Source(), Controller(), runtime.board, runtime.count.read
    )

    assert outcome.verified
    assert outcome.reason == "complete"
    assert not outcome.planned


def test_campaign_arrangement_verifies_stage_35_71_after_direct_drag(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    before = cv2.imread(str(root / "tests/fixtures/campaign_35_71_before_drag.png"))
    after = cv2.imread(str(root / "tests/fixtures/campaign_35_71_after_drag.png"))
    assert before is not None and after is not None
    runtime = CampaignRuntime(root / "assets")
    names = (
        (None, None, None, None, None),
        (None, None, "Voltmare", "Blitzmane", "Voltverine"),
        (None, "Clangnaga", "Zapantler", "Cheerspring", "Zapup"),
        ("Silversear", "Charflutter", "Hyphoria", "Frostique", "Sonarbat"),
        ("Azurion", "Waveflutter", "Tideon", None, None),
    )
    lookup = FormationLookup(
        CampaignFormation(
            35, (71,), "Lv.768", "test",
            tuple(tuple(runtime.catalog.find_name(name)[0] if name else None for name in row)
                  for row in names),
        ),
        "test", (),
    )
    drags = []
    monkeypatch.setattr(campaign_arrange.time, "sleep", lambda _: None)
    outcome = campaign_arrange.arrange_formation(
        Frame(before, 0, 1), lookup,
        SimpleNamespace(latest=lambda: Frame(after, 1, 2)),
        SimpleNamespace(swipe=lambda start, end, duration: drags.append((start, end, duration))),
        runtime.board, lambda image: 15,
    )

    assert outcome.reason == "complete"
    assert outcome.verified
    assert [(swap.source, swap.target) for swap in outcome.sent] == [((1, 3), (4, 5))]
    assert len(drags) == 1
    assert drags[0][2] == 900


def test_campaign_battle_waits_for_deployment_bar_to_disappear(monkeypatch):
    bar = np.ones((960, 540, 3), np.uint8)
    battle = np.zeros((960, 540, 3), np.uint8)
    frames = iter((Frame(bar, 1, 1), Frame(bar, 2, 2), Frame(battle, 3, 3)))
    taps = []
    monkeypatch.setattr(campaign_arrange.time, "sleep", lambda _: None)

    outcome = campaign_arrange.start_auto_battle(
        SimpleNamespace(latest=lambda: next(frames)),
        SimpleNamespace(tap=lambda point: taps.append(point)),
        lambda image: bool(image[0, 0, 0]),
    )

    assert outcome.started
    assert outcome.frame.image is battle
    assert taps == [Point(425, 900)]


def test_campaign_battle_confirms_incomplete_team_popup_until_it_disappears(monkeypatch):
    image = cv2.imread(
        str(Path(__file__).resolve().parent / "fixtures/campaign_incomplete_team_confirm.jpg")
    )
    assert image is not None
    popup = np.zeros((960, 540, 3), np.uint8)
    popup[200:727] = cv2.resize(image, (540, 527))
    battle = np.zeros_like(popup)
    assert campaign_arrange.detect_incomplete_team_confirm(popup) == Point(389, 610)
    assert campaign_arrange.detect_incomplete_team_confirm(battle) is None
    clock = [0.0]
    frames = iter((popup, popup, popup, battle))
    taps = []

    def wait(seconds):
        clock[0] += seconds

    monkeypatch.setattr(campaign_arrange.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(campaign_arrange.time, "sleep", wait)
    outcome = campaign_arrange.start_auto_battle(
        SimpleNamespace(latest=lambda: Frame(next(frames), clock[0], int(clock[0]))),
        SimpleNamespace(tap=taps.append),
        lambda image: False,
    )

    assert outcome.started
    assert outcome.frame.image is battle
    assert taps == [Point(425, 900), Point(389, 610), Point(389, 610)]


def test_campaign_arrangement_sends_independent_batches_then_verifies():
    lookup, frame, board, source, controller, current, count = _arrangement_game()
    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: count
    )
    assert outcome.reason == "complete"
    assert outcome.verified
    assert len(outcome.planned) == len(controller.drags)
    assert source.captures < len(controller.drags)
    assert board.scans == source.captures + 1
    assert all(
        current[(placement.row, placement.column)] == placement.tatari.name
        for placement in lookup.positions
    )


def test_campaign_arrangement_places_other_tiers_by_family():
    lookup, frame, board, source, controller, current, count = _arrangement_game(variant=True)

    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: count
    )

    assert outcome.verified
    assert len(controller.drags) >= 2
    assert all(
        current[(placement.row, placement.column)] == placement.tatari.name
        for placement in lookup.positions
    )


def test_campaign_arrangement_stops_after_a_missed_calibration_drag():
    lookup, frame, board, source, controller, _, count = _arrangement_game(fail_first_drag=True)
    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: count
    )
    assert outcome.reason == "drag_missed"
    assert len(controller.drags) == 1
    assert source.captures == 1


def test_campaign_arrangement_accepts_fourteen_recommended_tatari():
    lookup, frame, board, source, controller, current, _ = _arrangement_game()
    assert lookup.formation is not None
    removed = lookup.positions[-1]
    cells = [list(row) for row in lookup.formation.board]
    cells[removed.row - 1][removed.column - 1] = None
    formation = replace(
        lookup.formation, board=tuple(tuple(row) for row in cells)
    )
    lookup = FormationLookup(formation, "test", ())
    current.pop((removed.row, removed.column))

    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: 14
    )

    assert outcome.verified
    assert len(current) == 14
    assert all(
        current[(placement.row, placement.column)] == placement.tatari.name
        for placement in lookup.positions
    )


def test_campaign_arrangement_waits_for_visible_deployment_bar():
    lookup, frame, board, source, controller, _, _ = _arrangement_game()

    outcome = campaign_arrange.arrange_formation(
        frame,
        lookup,
        source,
        controller,
        board,
        lambda image: 15,
        can_act=lambda image: False,
    )

    assert outcome.reason == "screen_unavailable"
    assert controller.drags == []
    assert source.captures == 0


def test_campaign_arrangement_rejects_missing_identity_without_drag():
    lookup, frame, board, source, controller, current, count = _arrangement_game()
    current.pop(next(iter(current)))

    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: count
    )

    assert outcome.reason == "board_unverified"
    assert controller.drags == []
    assert source.captures == 0


def test_campaign_arrangement_reports_persistent_mismatch():
    lookup, frame, board, source, controller, _, count = _arrangement_game()
    original_drag = controller.swipe

    def lose_second_drag(start, end, duration_ms):
        if controller.drags:
            controller.drags.append((start, end))
        else:
            original_drag(start, end, duration_ms)

    controller.swipe = lose_second_drag
    outcome = campaign_arrange.arrange_formation(
        frame, lookup, source, controller, board, lambda image: count, max_batches=2
    )

    assert outcome.reason == "drag_missed"
    assert len(controller.drags) >= 2
    assert source.captures == 2
