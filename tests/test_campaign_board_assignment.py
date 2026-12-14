from pathlib import Path

import cv2
from gametool.features.campaign.board.assignment import (
    assign_families,
    suppress_recall_for_complete_board,
    verified_partial_recommended_inventory,
    verified_recommended_inventory,
)
from gametool.features.campaign.deployment.recall import select_recall_candidates
from gametool.features.campaign.runtime import CampaignRuntime


def test_campaign_board_assignment_finds_two_units_with_hidden_badges():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_fifteen_two_hidden.png"))
    assert image is not None
    families = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-40").positions
    }

    actual = assign_families(image, runtime.board, families)

    assert actual is not None
    assert len(actual) == 15
    assert actual[(3, 1)] == "zapup"
    assert actual[(4, 1)] == "capywata"
    assert set(actual.values()) == families


def test_campaign_board_assignment_uses_sprite_details_to_find_missing_family():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_thirteen_two_missing.png"))
    assert image is not None
    families = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-40").positions
    }

    actual = assign_families(image, runtime.board, families, count=13)

    assert actual is not None
    assert len(actual) == 13
    assert actual[(5, 4)] == "dewgrub"
    assert families - set(actual.values()) == {"waddledo", "blueflick"}


def test_campaign_board_assignment_reads_compressed_board_after_camera_zoom():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_small_board_14.png"))
    assert image is not None
    families = {
        placement.tatari.family.casefold()
        for placement in runtime.formation("35-41").positions
    }

    actual = assign_families(image, runtime.board, families, count=14)

    assert actual is not None
    assert len(actual) == 14
    assert actual[(2, 2)] == "voltkit"
    assert families - set(actual.values()) == {"clucky"}


def test_campaign_board_assignment_reads_intermediate_board_at_stage_35_61():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-61_top_title.png"))
    assert image is not None
    families = {
        runtime.catalog.find_name(name)[0].family.casefold()
        for name in (
            "Blitzmane", "Rockwu", "Serrabloom", "Clangnaga", "Voltverine",
            "Zapantler", "Charflutter", "Hyphoria", "Cheerspring", "Frostique",
            "Clucky", "Azurion", "Waveflutter", "Tideon", "Silversear",
        )
    }

    actual = assign_families(image, runtime.board, families)

    assert actual is not None
    assert len(actual) == 15
    assert actual[(4, 1)] == "clucky"
    assert set(actual.values()) == families
    candidates = select_recall_candidates(runtime.board.rank_slots(image, families), families)
    assert [(slot.row, slot.column, item.tatari.name) for slot, item in candidates] == [
        (4, 1, "Solaflora")
    ]
    assert suppress_recall_for_complete_board(image, runtime.board, families, 15, candidates) == ()
    assert suppress_recall_for_complete_board(image, runtime.board, families, 14, candidates) == candidates


def test_campaign_board_assignment_prefers_formation_variants_after_battle():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-71_top_title.png"))
    assert image is not None
    lookup = runtime.formation("35-70")
    expected = {
        (placement.row, placement.column): placement.tatari.family.casefold()
        for placement in lookup.positions
    }

    assert assign_families(
        image,
        runtime.board,
        set(expected.values()),
        preferred_names={placement.tatari.name.casefold() for placement in lookup.positions},
    ) == expected


def test_campaign_board_assignment_recovers_missing_zapup_without_full_recall_scan():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-71_missing_zapup.png"))
    assert image is not None
    lookup = runtime.formation("35-70")
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    names = {placement.tatari.name.casefold() for placement in lookup.positions}

    observed = verified_recommended_inventory(image, runtime.board, families, names, 14)

    assert observed is not None
    assert len(observed) == 14
    assert families - set(observed.values()) == {"zapup"}
    assert observed[(4, 5)] == "zaplet"


def test_campaign_board_assignment_accepts_wgc_frame_with_one_covered_badge():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_stage_35-71_wgc_hidden_badge.png"))
    assert image is not None
    lookup = runtime.formation("35-70")
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    names = {placement.tatari.name.casefold() for placement in lookup.positions}

    observed = verified_recommended_inventory(image, runtime.board, families, names, 14)

    assert observed is not None
    assert len(observed) == 14
    assert families - set(observed.values()) == {"zapup"}
    assert observed[(2, 4)] == "zappur"


def test_campaign_board_assignment_verifies_stage_35_75_partial_team_with_hidden_badges():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(
        str(root / "tests/fixtures/campaign_stage_35-75_partial_hidden_badges.png")
    )
    assert image is not None
    names = {
        "Seaswirl", "Blitzmane", "Serrabloom", "Stoodbeak", "Zapantler",
        "Cheerspring", "Hyphoria", "Charflutter", "Silversear", "Clangnaga",
        "Frostique", "Tideon", "Waveflutter", "Azurion", "Clucky",
    }
    families = {runtime.catalog.find_name(name)[0].family.casefold() for name in names}
    preferred_names = {name.casefold() for name in names}

    observed = verified_partial_recommended_inventory(
        image, runtime.board, families, preferred_names, 13
    )

    assert observed is not None
    assert len(observed) == 13
    assert families - set(observed.values()) == {"sealing", "waddledo"}
    assert observed[(2, 4)] == "zappur"
    assert observed[(5, 5)] == "clucky"
    assert verified_partial_recommended_inventory(
        image, runtime.board, families, preferred_names, 14
    ) is None


def test_campaign_board_assignment_verifies_stage_35_75_after_waddledo_deployment():
    root = Path(__file__).resolve().parents[1]
    runtime = CampaignRuntime(root / "assets")
    image = cv2.imread(str(root / "tests/fixtures/campaign_water_sealoon_edge.png"))
    assert image is not None
    lookup = runtime.formation("35-75")
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    names = {placement.tatari.name.casefold() for placement in lookup.positions}

    observed = verified_partial_recommended_inventory(
        image, runtime.board, families, names, 14
    )

    assert observed is not None
    assert len(observed) == 14
    assert observed[(3, 1)] == "waddledo"
    assert families - set(observed.values()) == {"sealing"}
