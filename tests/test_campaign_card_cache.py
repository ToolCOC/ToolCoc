import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from gametool.core import Point
from gametool.features.campaign.card_cache import CampaignCardCache, campaign_card_cache_root
from gametool.tatari_assets import TatariCatalog


def test_campaign_card_cache_moves_out_of_log_directory(tmp_path: Path):
    output = tmp_path / "campaign/output"
    previous = output / "card_cache/profile/catalog"
    previous.mkdir(parents=True)
    (previous / "index.json").write_text("old")
    (previous / "sample.png").write_bytes(b"sample")
    destination = tmp_path / "campaign/card_cache/profile/catalog"
    destination.mkdir(parents=True)
    (destination / "index.json").write_text("new")

    assert campaign_card_cache_root(output) == tmp_path / "campaign/card_cache"
    assert not (output / "card_cache").exists()
    assert (destination / "index.json").read_text() == "new"
    assert (destination / "sample.png").read_bytes() == b"sample"


def test_campaign_card_cache_persists_account_checked_and_available_crops(tmp_path: Path):
    tatari = TatariCatalog(Path(__file__).resolve().parents[1] / "assets").find_name("Sealoon")[0]
    rng = np.random.default_rng(4)
    available = np.zeros((960, 540, 3), np.uint8)
    checked = available.copy()
    available[610:680, 65:135] = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    checked[610:680, 65:135] = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    cache = CampaignCardCache(tmp_path, "emulator-5554", Path(__file__).resolve().parents[1] / "assets")

    cache.remember(available, checked, Point(100, 645), tatari)

    restored = CampaignCardCache(tmp_path, "emulator-5554", Path(__file__).resolve().parents[1] / "assets")
    assert restored.match(available, Point(100, 645), "available", "water") == (
        "sealing",
        2,
    )
    assert restored.match(checked, Point(100, 645), "checked", "water") == (
        "sealing",
        2,
    )
    assert (
        CampaignCardCache(tmp_path, "other-account", Path(__file__).resolve().parents[1] / "assets").match(
            checked, Point(100, 645), "checked", "water"
        )
        is None
    )
    different = checked.copy()
    different[610:680, 65:135] = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    assert restored.match(different, Point(100, 645), "checked", "water") is None
    assert any(tmp_path.rglob("*.png"))


def test_campaign_card_cache_matches_small_horizontal_shift(tmp_path: Path):
    tatari = TatariCatalog(Path(__file__).resolve().parents[1] / "assets").find_name("Cluckeroo")[0]
    rng = np.random.default_rng(7)
    card = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    image = np.zeros((960, 540, 3), np.uint8)
    moved = image.copy()
    image[610:680, 65:135] = card
    moved[610:680, 68:138] = card
    cache = CampaignCardCache(tmp_path, "emulator-5554", Path(__file__).resolve().parents[1] / "assets")
    cache.remember(image, image, Point(100, 645), tatari)

    assert cache.match(moved, Point(100, 645), "available", "grass") == ("clucky", 2)


def test_campaign_card_cache_invalidates_when_stars_change(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/campaign_captures/roster_lightning_36_2_avd.png"))
    assert image is not None
    tatari = TatariCatalog(root / "assets").find_name("Cheerspring")[0]
    point = Point(143, 645)
    cache = CampaignCardCache(tmp_path, "emulator-5554", root / "assets")

    cache.remember_available(image, point, tatari)
    restored = CampaignCardCache(tmp_path, "emulator-5554", root / "assets")
    assert restored.match(image, point, "available", "lightning") == ("cheerling", 3)

    upgraded = image.copy()
    upgraded[point.y + 35 : point.y + 47, point.x - 30 : point.x + 30] = (255, 0, 0)
    assert restored.match(upgraded, point, "available", "lightning") is None


def test_verified_cheerspring_portrait_overrides_poisoned_cache(monkeypatch):
    from gametool.features.campaign.deployment.deploy import (
        CampaignCardFeatureMatcher,
        _identify_roster_card,
    )
    from gametool.features.campaign.runtime import CampaignRuntime

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_38-10_cheerspring_fresh.jpg"))
    assert image is not None
    board = CampaignRuntime(root / "assets").board
    zaplet = TatariCatalog(root / "assets").get("Zaplet", 1)
    assert zaplet is not None
    monkeypatch.setattr(CampaignCardFeatureMatcher, "match", lambda *_args: zaplet)

    class WrongCache:
        def match(self, *_args):
            return ("zaplet", 1)

    card = _identify_roster_card(image, Point(143, 645), board, "lightning", WrongCache())
    uncached = _identify_roster_card(image, Point(143, 645), board, "lightning")
    other = _identify_roster_card(image, Point(55, 645), board, "lightning", WrongCache())

    assert card is not None
    assert (card.family, card.tier) == ("Cheerling", 3)
    assert uncached is not None
    assert (uncached.family, uncached.tier) == ("Cheerling", 3)
    assert other is not None
    assert (other.family, other.tier) == ("Zaplet", 1)


def test_campaign_card_cache_discards_mislabeled_verified_portrait(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    portrait = cv2.imread(str(root / "assets/campaign/roster_verified/cheerling/3/pose-2.png"))
    assert portrait is not None
    image = np.zeros((960, 540, 3), np.uint8)
    point = Point(143, 645)
    image[point.y - 35 : point.y + 30, point.x - 35 : point.x + 35] = portrait
    zaplet = TatariCatalog(root / "assets").get("Zaplet", 1)
    assert zaplet is not None
    cache = CampaignCardCache(tmp_path, "emulator-5554", root / "assets")
    cache.directory.mkdir(parents=True)
    assert cv2.imwrite(
        str(cache.directory / "wrong.png"),
        image[point.y - 35 : point.y + 48, point.x - 35 : point.x + 35],
    )
    (cache.directory / "index.json").write_text(
        json.dumps([{
            "family": "zaplet",
            "tier": 1,
            "state": "available",
            "element": "lightning",
            "file": "wrong.png",
        }]),
        encoding="utf-8",
    )

    restored = CampaignCardCache(tmp_path, "emulator-5554", root / "assets")

    assert restored.match(image, point, "available", "lightning") is None
    restored.remember_available(image, point, zaplet)
    assert restored.match(image, point, "available", "lightning") is None
    cheerling = TatariCatalog(root / "assets").find_name("Cheerspring")[0]
    restored.remember_available(image, point, cheerling)
    assert restored.match(image, point, "available", "lightning") == ("cheerling", 3)


def test_campaign_card_cache_reidentifies_sharpup_after_catalog_update(tmp_path: Path):
    from gametool.features.campaign.deployment.deploy import _identify_roster_card
    from gametool.features.campaign.runtime import CampaignRuntime

    root = Path(__file__).resolve().parents[1]
    crop = cv2.imread(str(root / "tests/campaign_captures/roster_sharpup_mislabeled_avd.png"))
    assert crop is not None and crop.shape == (83, 70, 3)
    image = np.zeros((960, 540, 3), np.uint8)
    point = Point(270, 645)
    image[point.y - 35 : point.y + 48, point.x - 35 : point.x + 35] = crop

    assets = tmp_path / "assets"
    catalog = assets / "tatari"
    catalog.mkdir(parents=True)
    (catalog / "manifest.json").write_text("old catalog", encoding="utf-8")
    cached = CampaignCardCache(tmp_path / "cache", "emulator-5554", assets)
    punchimp = TatariCatalog(root / "assets").get("Punchimp", 1)
    assert punchimp is not None
    cached.remember_available(image, point, punchimp)
    assert cached.match(image, point, "available", "rock") == ("punchimp", 1)

    (catalog / "manifest.json").write_text("catalog with Sharpup", encoding="utf-8")
    refreshed = CampaignCardCache(tmp_path / "cache", "emulator-5554", assets)
    assert refreshed.match(image, point, "available", "rock") is None
    detected = _identify_roster_card(
        image, point, CampaignRuntime(root / "assets").board, "rock", refreshed
    )
    assert detected is not None
    assert (detected.family, detected.tier) == ("Sharpup", 1)


@pytest.mark.parametrize("previous_version", (None, b"recognition-v2"))
def test_campaign_card_cache_discards_labels_from_previous_recognizer(
    tmp_path: Path, previous_version: bytes | None
):
    root = Path(__file__).resolve().parents[1]
    assets = root / "assets"
    image = cv2.imread(str(root / "tests/campaign_captures/roster_lightning_production_31_66.png"))
    assert image is not None
    point = Point(233, 745)
    catalog_hash = hashlib.sha256()
    if previous_version is not None:
        catalog_hash.update(previous_version)
    catalog = assets / "tatari"
    for path in sorted(catalog.rglob("*")):
        if path.is_file() and path.suffix.lower() in (".json", ".png"):
            catalog_hash.update(path.relative_to(catalog).as_posix().encode())
            catalog_hash.update(path.read_bytes())
    legacy = tmp_path / hashlib.sha256(b"emulator-5554").hexdigest()[:16] / catalog_hash.hexdigest()[:16]
    legacy.mkdir(parents=True)
    crop = image[point.y - 35 : point.y + 48, point.x - 35 : point.x + 35]
    assert cv2.imwrite(str(legacy / "wrong.png"), crop)
    (legacy / "index.json").write_text(
        json.dumps([{
            "family": "voltfawn",
            "tier": 2,
            "state": "available",
            "element": "lightning",
            "file": "wrong.png",
        }]),
        encoding="utf-8",
    )

    refreshed = CampaignCardCache(tmp_path, "emulator-5554", assets)

    assert refreshed.match(image, point, "available", "lightning") is None
