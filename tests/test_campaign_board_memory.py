from pathlib import Path

import cv2
from gametool.features.campaign.board.assignment import (
    assign_families,
    suppress_recall_for_complete_board,
)
from gametool.features.campaign.board.memory import (
    CampaignBoardMemory,
    infer_inventory_from_board_memory,
    rank_from_board_memory,
    verified_retained_positions,
)
from gametool.features.campaign.deployment.recall import select_recall_candidates
from gametool.features.campaign.runtime import CampaignRuntime


def test_campaign_board_memory_recognizes_survivors_after_camera_zoom():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    previous = cv2.imread(str(root / "tests/fixtures/campaign_large_verified_15.png"))
    current = cv2.imread(str(root / "tests/fixtures/campaign_small_board_14.png"))
    assert previous is not None and current is not None
    memory = CampaignBoardMemory(
        "35-40",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in runtime.formation("35-40").positions
        },
        previous,
    )

    slots = rank_from_board_memory(current, 14, memory, runtime)

    assert slots is not None
    found = {
        slot.candidates[0].tatari.family.casefold()
        for slot in slots
        if slot.candidates
    }
    assert len(found) == 14
    assert "capywata" not in found
    assert "waddledo" in found


def test_campaign_board_memory_excludes_missing_unit_from_partial_inventory():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    previous = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-71_top_title.png"))
    current = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-71_missing_zapup.png"))
    assert previous is not None and current is not None
    lookup = runtime.formation("35-70")
    recommended = {placement.tatari.family.casefold() for placement in lookup.positions}
    memory = CampaignBoardMemory(
        "35-70",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in lookup.positions
        },
        previous,
    )

    slots = rank_from_board_memory(current, 14, memory, runtime)
    assert slots is not None
    inventory = infer_inventory_from_board_memory(memory, slots, recommended, 14)

    assert inventory == recommended - {"zapup"}


def test_campaign_board_memory_recalls_old_units_on_intermediate_stage_35_70():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    previous = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-61_board_memory.png"))
    current = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-70_intermediate.png"))
    assert previous is not None and current is not None
    names = (
        ("Blitzmane", "Rockwu", "Serrabloom", "Clangnaga", "Voltverine"),
        ("Zapantler", "Charflutter", "Hyphoria", "Cheerspring", "Frostique"),
        ("Clucky", "Azurion", "Waveflutter", "Tideon", None),
        (None, None, None, "Silversear", None),
    )
    memory = CampaignBoardMemory(
        "35-61",
        {
            (row + 2, column + 1): runtime.catalog.find_name(name)[0].family.casefold()
            for row, cells in enumerate(names)
            for column, name in enumerate(cells)
            if name is not None
        },
        previous,
    )
    recommended = {
        runtime.catalog.find_name(name)[0].family.casefold()
        for name in (
            "Sonarbat", "Voltmare", "Blitzmane", "Voltverine", "Clangnaga",
            "Zapantler", "Cheerspring", "Zapup", "Silversear", "Charflutter",
            "Hyphoria", "Frostique", "Azurion", "Waveflutter", "Tideon",
        )
    }

    slots = rank_from_board_memory(current, 15, memory, runtime)

    assert slots is not None
    candidates = select_recall_candidates(slots, recommended)
    assert {(slot.row, slot.column) for slot, _ in candidates} == {
        (2, 2), (2, 3), (4, 1)
    }
    assert suppress_recall_for_complete_board(
        current, runtime.board, recommended, 15, candidates, from_verified_memory=True
    ) == candidates


def test_campaign_board_memory_recovers_partial_team_after_two_additions():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    current = cv2.imread(str(root / "tests/fixtures/campaign_grass_frugagon_equipped.png"))
    assert current is not None
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-45").positions
    }
    memory = CampaignBoardMemory(
        "35-41",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in runtime.formation("35-41").positions
        },
        current,
    )
    slots = runtime.board.rank_slots(current, recommended)

    inventory = infer_inventory_from_board_memory(memory, slots, recommended, 14)

    assert inventory is not None and len(inventory) == 14
    assert "manteeny" in inventory
    assert "tindercub" in inventory
    assert "frugling" not in inventory


def test_campaign_board_memory_anchors_survivors_for_next_full_team():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    previous = cv2.imread(str(root / "tests/fixtures/campaign_verified_35-45.png"))
    current = cv2.imread(str(root / "tests/fixtures/campaign_unarranged_35-50.png"))
    assert previous is not None and current is not None
    memory = CampaignBoardMemory(
        "35-45",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in runtime.formation("35-45").positions
        },
        previous,
    )
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-50").positions
    }

    anchors = verified_retained_positions(current, memory, recommended)
    assigned = assign_families(current, runtime.board, recommended, anchors=anchors)

    assert len(anchors) == 10
    assert assigned is not None and len(assigned) == 15
    assert assigned[(2, 2)] == "voltkit"
    assert assigned[(1, 1)] == "ashlarva"
    assert assigned[(4, 3)] == "zapuni"


def test_campaign_board_memory_verifies_first_drag_with_unchanged_anchors():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    before = cv2.imread(str(root / "tests/fixtures/campaign_unarranged_35-50.png"))
    after = cv2.imread(str(root / "tests/fixtures/campaign_after_first_drag_35-50.png"))
    assert before is not None and after is not None
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-50").positions
    }
    retained = {
        (placement.row, placement.column): placement.tatari.family.casefold()
        for placement in runtime.formation("35-45").positions
        if placement.tatari.family.casefold() in recommended
    }
    retained.update({(1, 1): "ashlarva", (2, 4): "buddi", (3, 3): "zaplet", (3, 4): "punchimp", (4, 3): "zapuni"})
    memory = CampaignBoardMemory("35-50", retained, before)

    anchors = verified_retained_positions(after, memory, recommended)
    assigned = assign_families(after, runtime.board, recommended, anchors=anchors)

    assert len(anchors) == 13
    assert assigned is not None
    assert assigned[(1, 3)] == "zaplet"
    assert (3, 3) not in assigned


def test_campaign_board_memory_handles_extra_badge_from_overlapping_sprite():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    before = cv2.imread(str(root / "tests/fixtures/campaign_verified_35-50.png"))
    after = cv2.imread(str(root / "tests/fixtures/campaign_unarranged_35-51.png"))
    assert before is not None and after is not None
    memory = CampaignBoardMemory(
        "35-50",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in runtime.formation("35-50").positions
        },
        before,
    )

    slots = rank_from_board_memory(after, 15, memory, runtime)

    assert slots is not None
    found = {
        (slot.row, slot.column): slot.candidates[0].tatari.family.casefold()
        for slot in slots
        if slot.candidates
    }
    assert len(found) == 15
    assert found[(1, 3)] == "zaplet"
    assert found[(3, 5)] == "buddi"


def test_campaign_board_memory_assigns_when_compact_badges_are_covered():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    previous = cv2.imread(str(root / "tests/fixtures/campaign_verified_35-55.png"))
    current = cv2.imread(str(root / "tests/fixtures/campaign_unarranged_35-60.png"))
    assert previous is not None and current is not None
    memory = CampaignBoardMemory(
        "35-55",
        {
            (placement.row, placement.column): placement.tatari.family.casefold()
            for placement in runtime.formation("35-55").positions
        },
        previous,
    )
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-60").positions
    }

    anchors = verified_retained_positions(current, memory, recommended)
    assigned = assign_families(current, runtime.board, recommended, anchors=anchors)

    assert len(anchors) == 12
    assert assigned is not None and len(assigned) == 15
    assert assigned[(3, 5)] == "voltkit"
    assert assigned[(2, 1)] == "punchimp"


def test_campaign_board_assignment_locates_rockwu_after_compact_drags():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_after_22_drags_35-60.png"))
    assert image is not None
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-60").positions
    }
    diagnostics: dict = {}

    assigned = assign_families(image, runtime.board, recommended, diagnostics)

    assert assigned is not None, diagnostics
    assert assigned[(4, 5)] == "punchimp"
    assert (1, 4) not in assigned


def test_campaign_board_memory_rejects_cached_identity_in_empty_compact_cell():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_after_22_drags_35-60.png"))
    assert image is not None
    recommended = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-60").positions
    }
    actual = assign_families(image, runtime.board, recommended)
    assert actual is not None
    stale = dict(actual)
    stale[(1, 4)] = stale.pop((4, 5))
    memory = CampaignBoardMemory("35-60", stale, image)

    retained = verified_retained_positions(image, memory, recommended)
    slots = rank_from_board_memory(image, 15, memory, runtime)

    assert (1, 4) not in retained
    assert slots is not None
    assert slots[19].candidates[0].tatari.family.casefold() == "punchimp"
    assert not slots[3].candidates
