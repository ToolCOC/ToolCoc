from pathlib import Path

import numpy as np

from gametool.campaign_card_cache import CampaignCardCache
from gametool.core import Point
from gametool.tatari_assets import TatariCatalog


def test_campaign_card_cache_persists_account_checked_and_available_crops(tmp_path: Path):
    tatari = TatariCatalog(Path(__file__).resolve().parents[1] / "assets").find_name("Sealoon")[0]
    rng = np.random.default_rng(4)
    available = np.zeros((960, 540, 3), np.uint8)
    checked = available.copy()
    available[610:680, 65:135] = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    checked[610:680, 65:135] = rng.integers(0, 256, (70, 70, 3), dtype=np.uint8)
    cache = CampaignCardCache(tmp_path, "emulator-5554")

    cache.remember(available, checked, Point(100, 645), tatari)

    restored = CampaignCardCache(tmp_path, "emulator-5554")
    assert restored.match(available, Point(100, 645), "available", "water") == (
        "sealing",
        2,
    )
    assert restored.match(checked, Point(100, 645), "checked", "water") == (
        "sealing",
        2,
    )
    assert (
        CampaignCardCache(tmp_path, "other-account").match(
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
    cache = CampaignCardCache(tmp_path, "emulator-5554")
    cache.remember(image, image, Point(100, 645), tatari)

    assert cache.match(moved, Point(100, 645), "available", "grass") == ("clucky", 2)
