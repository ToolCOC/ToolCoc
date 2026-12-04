import json
from collections import Counter
from pathlib import Path

import cv2
import pytest

from gametool.tatari_assets import TatariCatalog


def test_catalog_resolves_every_copied_image():
    assets = Path(__file__).resolve().parents[1] / "assets"
    catalog = TatariCatalog(assets)
    image_paths = set((assets / "tatari").rglob("*.png"))

    assert len(catalog.entries) == 264
    assert {entry.image_path for entry in catalog.entries} == image_paths
    assert Counter(entry.element for entry in catalog.entries if entry.tier == 1) == {
        "fire": 14,
        "water": 14,
        "grass": 14,
        "rock": 15,
        "lightning": 14,
    }
    firecoil = catalog.get("ASHLARVA", 2)
    assert firecoil is not None
    assert firecoil.name == "Firecoil"
    assert firecoil.image_path.name == "t2-firecoil.png"
    assert firecoil.element == "fire"
    assert catalog.find_name("fireCOIL") == (firecoil,)
    assert [entry.tier for entry in catalog.family("ashlarva")] == [1, 2, 3, 4]
    assert [entry.name for entry in catalog.family("wattail")] == [
        "Wattail",
        "Dampere",
        "Beavervolt",
        "Paddlezap",
    ]
    assert [entry.name for entry in catalog.family("bonobean")] == [
        "Bonobean",
        "Titanape",
        "Grangutan",
        "Primakong",
    ]
    assert catalog.get("Wattail", 4).element == "lightning"
    assert catalog.get("Bonobean", 4).element == "grass"
    assert [entry.name for entry in catalog.family("sharpup")] == [
        "Sharpup",
        "Scrawurst",
        "Sketchund",
        "Scribbadger",
    ]
    assert all(entry.element == "rock" for entry in catalog.family("sharpup"))
    assert all(
        cv2.imread(str(entry.image_path), cv2.IMREAD_UNCHANGED).shape == (256, 256, 4)
        for entry in catalog.family("sharpup")
    )
    for family in ("wattail", "bonobean"):
        for entry in catalog.family(family):
            assert cv2.imread(str(entry.image_path), cv2.IMREAD_UNCHANGED) is not None
    assert catalog.get("unknown", 1) is None


def test_catalog_lists_one_searchable_representative_per_family():
    catalog = TatariCatalog(Path(__file__).resolve().parents[1] / "assets")

    choices = catalog.family_representatives()

    assert len(choices) == 71
    assert len({unit.family for unit in choices}) == len(choices)
    assert next(unit for unit in choices if unit.family == "Ashlarva").name == "Charflutter"
    assert next(unit for unit in choices if unit.family == "Clucky").name == "Clucky"
    assert [unit.name for unit in catalog.family_representatives(query="firecoil")] == [
        "Charflutter"
    ]
    assert [unit.name for unit in catalog.family_representatives(query="ASHLARVA")] == [
        "Charflutter"
    ]
    assert all(unit.element == "water" for unit in catalog.family_representatives(element="water"))
    assert len(catalog.family_representatives(element="water")) == 14


def test_catalog_rejects_path_outside_tatari_directory(tmp_path: Path):
    directory = tmp_path / "tatari"
    directory.mkdir()
    (tmp_path / "outside.png").write_bytes(b"image")
    (directory / "manifest.json").write_text(
        json.dumps({"Example": {"1": {"name": "Example", "file": "../outside.png"}}}),
        encoding="utf-8",
    )
    (directory / "elements.json").write_text(
        json.dumps({"families": {"Example": "fire"}}), encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Invalid Tatari image"):
        TatariCatalog(tmp_path)


def test_catalog_rejects_missing_element_classification(tmp_path: Path):
    directory = tmp_path / "tatari"
    directory.mkdir()
    (directory / "manifest.json").write_text(
        json.dumps({"Example": {"1": {"name": "Example", "file": "example.png"}}}),
        encoding="utf-8",
    )
    (directory / "elements.json").write_text(json.dumps({"families": {}}), encoding="utf-8")

    with pytest.raises(ValueError, match="cover every family"):
        TatariCatalog(tmp_path)
