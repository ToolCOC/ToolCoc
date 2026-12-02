from types import SimpleNamespace

import numpy as np

from gametool.campaign_retry import CampaignLossTracker, retry_if_defeated
from gametool.core import Frame, Point


def test_campaign_loss_tracker_persists_three_loss_limit(tmp_path):
    path = tmp_path / "losses.json"
    tracker = CampaignLossTracker(path, "emulator-5554")

    assert tracker.record("35-45") == 1
    assert tracker.record("35-45") == 2
    assert CampaignLossTracker(path, "emulator-5554").record("35-45") == 3
    assert tracker.record("35-45") == 3
    assert CampaignLossTracker(path, "another-avd").count("35-45") == 0

    tracker.clear("35-45")
    assert CampaignLossTracker(path, "emulator-5554").count("35-45") == 0


def test_campaign_retry_stops_before_click_after_third_loss(tmp_path):
    tracker = CampaignLossTracker(tmp_path / "losses.json", "emulator-5554")
    tracker.record("35-45")
    tracker.record("35-45")
    defeat = Frame(np.zeros((960, 540, 3), np.uint8), 0, 1)
    taps = []

    result = retry_if_defeated(
        defeat,
        SimpleNamespace(latest=lambda: defeat),
        SimpleNamespace(tap=taps.append),
        lambda image: Point(196, 831),
        lambda image: False,
        lambda image: None,
        tracker,
        stage_hint="35-45",
    )

    assert result is not None
    assert result.reason == "loss_limit"
    assert result.losses == 3
    assert taps == []


def test_campaign_retry_discovers_stage_after_click(tmp_path, monkeypatch):
    tracker = CampaignLossTracker(tmp_path / "losses.json", "emulator-5554")
    defeat = Frame(np.zeros((960, 540, 3), np.uint8), 0, 1)
    home = Frame(np.ones((960, 540, 3), np.uint8), 1, 2)
    taps = []
    monkeypatch.setattr("gametool.campaign_retry.time.sleep", lambda seconds: None)

    result = retry_if_defeated(
        defeat,
        SimpleNamespace(latest=lambda: home),
        SimpleNamespace(tap=taps.append),
        lambda image: Point(196, 831) if image is defeat.image else None,
        lambda image: image is home.image,
        lambda image: (35, 45) if image is home.image else None,
        tracker,
    )

    assert result is not None
    assert result.reason == "retry"
    assert result.stage == "35-45"
    assert result.losses == 1
    assert result.frame is home
    assert taps == [Point(196, 831)]
