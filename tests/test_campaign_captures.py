"""Check labeled real screenshots through the campaign recognition flow."""

import json
from pathlib import Path

import cv2
import pytest

from gametool import campaign_board_assignment
from gametool.campaign_board_assignment import verified_campaign_inventory
from gametool.campaign_runtime import CampaignRuntime


@pytest.fixture(scope="module")
def runtime():
    return CampaignRuntime(Path(__file__).resolve().parents[1] / "assets")


@pytest.mark.parametrize(
    "filename,expected",
    json.loads(
        (Path(__file__).resolve().parent / "campaign_captures/cases.json").read_text(
            encoding="utf-8"
        )
    ).items(),
)
def test_campaign_capture_recognizes_stage_count_and_missing_families(runtime, filename, expected):
    image = cv2.imread(str(Path(__file__).resolve().parent / "campaign_captures" / filename))
    assert image is not None, filename
    stage = runtime.stage.read(image)
    assert stage is not None
    assert f"{stage[0]}-{stage[1]}" == expected["stage"]
    count = runtime.count.read(image)
    assert count == expected["count"]
    lookup = runtime.formation(expected["stage"])
    assert lookup.formation is not None
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    names = {placement.tatari.name.casefold() for placement in lookup.positions}
    observed = verified_campaign_inventory(image, runtime.board, families, names, count)
    assert observed is not None
    assert len(observed) == count
    assert sorted(families - set(observed.values())) == sorted(expected["missing"])


def test_campaign_capture_reuses_verified_board_when_only_roster_changes(monkeypatch):
    image = cv2.imread(
        str(Path(__file__).resolve().parent / "campaign_captures/diagnosis_35-75.png")
    )
    assert image is not None
    runtime = CampaignRuntime(Path(__file__).resolve().parents[1] / "assets")
    lookup = runtime.formation("35-75")
    families = {placement.tatari.family.casefold() for placement in lookup.positions}
    names = {placement.tatari.name.casefold() for placement in lookup.positions}
    observed = campaign_board_assignment.verified_campaign_inventory(
        image, runtime.board, families, names, 13
    )
    assert observed is not None
    changed_roster = image.copy()
    changed_roster[640, 150] = 0
    monkeypatch.setattr(
        campaign_board_assignment,
        "verified_partial_recommended_inventory",
        lambda *args: pytest.fail("Unchanged board should reuse its verified inventory"),
    )

    assert campaign_board_assignment.verified_campaign_inventory(
        changed_roster, runtime.board, families, names, 13
    ) == observed
