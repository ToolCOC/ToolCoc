"""Reuse verified campaign card portraits from the same AVD profile."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from gametool.core import Point
from gametool.tatari_assets import TatariReference


def campaign_card_cache_root(output: Path) -> Path:
    root = output.parent / "card_cache"
    previous = output / "card_cache"
    if previous.is_dir():
        for source in previous.rglob("*"):
            target = root / source.relative_to(previous)
            if source.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif source.is_file() and not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        shutil.rmtree(previous)
    return root


class CampaignCardCache:
    def __init__(self, root: Path, profile: str, asset_root: Path):
        catalog = asset_root / "tatari"
        catalog_hash = hashlib.sha256()
        catalog_hash.update(b"recognition-v4")
        for path in sorted(catalog.rglob("*")):
            if path.is_file() and path.suffix.lower() in (".json", ".png"):
                catalog_hash.update(path.relative_to(catalog).as_posix().encode())
                catalog_hash.update(path.read_bytes())
        self.directory = (
            root
            / hashlib.sha256(profile.encode()).hexdigest()[:16]
            / catalog_hash.hexdigest()[:16]
        )
        self.samples: dict[tuple[str, int, str, str], np.ndarray] = {}
        self.verified_portraits: dict[tuple[str, int], tuple[np.ndarray, ...]] = {}
        for path in sorted((asset_root / "campaign/roster_verified").glob("*/*/*.png")):
            portrait = cv2.imread(str(path))
            if portrait is None or portrait.shape != (65, 70, 3):
                raise ValueError(f"Invalid verified roster portrait: {path}")
            key = (path.parent.parent.name, int(path.parent.name))
            self.verified_portraits[key] = (*self.verified_portraits.get(key, ()), portrait)
        manifest = self.directory / "index.json"
        if not manifest.is_file():
            return
        for entry in json.loads(manifest.read_text(encoding="utf-8")):
            image = cv2.imread(str(self.directory / entry["file"]))
            sample_key = (entry["family"], entry["tier"], entry["state"], entry["element"])
            if (
                image is not None
                and image.shape[:2] == (83, 70)
                and not self._conflicts_with_verified(image, sample_key)
            ):
                self.samples[sample_key] = image

    def _conflicts_with_verified(
        self, crop: np.ndarray, key: tuple[str, int, str, str]
    ) -> bool:
        if key[2] != "available":
            return False
        return any(
            (family, tier) != key[:2]
            and float(np.mean(cv2.absdiff(crop[:65], portrait))) < 12
            for (family, tier), portraits in self.verified_portraits.items()
            for portrait in portraits
        )

    def remember(
        self,
        before: np.ndarray,
        after: np.ndarray,
        point: Point,
        tatari: TatariReference,
    ) -> None:
        self._remember(before, point, tatari, "available")
        self._remember(after, point, tatari, "checked")

    def remember_available(self, image: np.ndarray, point: Point, tatari: TatariReference) -> None:
        self._remember(image, point, tatari, "available")

    def discard_available(self, family: str, tier: int, element: str) -> None:
        key = (family, tier, "available", element)
        if self.samples.pop(key, None) is None:
            return
        filename = hashlib.sha256(":".join(map(str, key)).encode()).hexdigest()[:16] + ".png"
        (self.directory / filename).unlink(missing_ok=True)
        self._write_index()

    def _remember(
        self,
        image: np.ndarray,
        point: Point,
        tatari: TatariReference,
        state: Literal["available", "checked"],
    ) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        crop = image[point.y - 35 : point.y + 48, point.x - 35 : point.x + 35].copy()
        if crop.shape[:2] != (83, 70):
            return
        key = (tatari.family.casefold(), tatari.tier, state, tatari.element)
        if self._conflicts_with_verified(crop, key):
            return
        filename = hashlib.sha256(":".join(map(str, key)).encode()).hexdigest()[:16] + ".png"
        if not cv2.imwrite(str(self.directory / filename), crop):
            raise OSError(f"Could not save campaign card: {filename}")
        self.samples[key] = crop
        self._write_index()

    def _write_index(self) -> None:
        entries = [
            {
                "family": family,
                "tier": tier,
                "state": state,
                "element": element,
                "file": hashlib.sha256(f"{family}:{tier}:{state}:{element}".encode()).hexdigest()[
                    :16
                ]
                + ".png",
            }
            for family, tier, state, element in self.samples
        ]
        temporary = self.directory / "index.tmp"
        temporary.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.directory / "index.json")

    def match(
        self,
        image: np.ndarray,
        point: Point,
        state: Literal["available", "checked"],
        element: str,
    ) -> tuple[str, int] | None:
        region = image[point.y - 42 : point.y + 55, point.x - 42 : point.x + 42]
        if region.shape[:2] != (97, 84):
            return None
        ranked: dict[str, tuple[float, int]] = {}
        for (family, tier, sample_state, sample_element), sample in self.samples.items():
            if sample_state != state or sample_element != element:
                continue
            scores = cv2.matchTemplate(region, sample, cv2.TM_CCOEFF_NORMED)
            scores = np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)
            _, score, _, location = cv2.minMaxLoc(scores)
            aligned = region[location[1] : location[1] + 83, location[0] : location[0] + 70]
            if (
                float(np.mean(cv2.absdiff(aligned, sample))) >= 12
                or float(np.mean(cv2.absdiff(aligned[70:], sample[70:]))) >= 5
            ):
                continue
            previous = ranked.get(family)
            if previous is None or score > previous[0]:
                ranked[family] = (score, tier)
        if not ranked:
            return None
        ordered = sorted(
            ((score, family, tier) for family, (score, tier) in ranked.items()), reverse=True
        )
        best = ordered[0]
        second = ordered[1][0] if len(ordered) > 1 else 0.0
        return (best[1], best[2]) if best[0] >= 0.82 and best[0] - second >= 0.08 else None
