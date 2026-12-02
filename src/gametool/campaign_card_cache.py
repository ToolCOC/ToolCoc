"""Reuse verified campaign card portraits from the same AVD profile."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from gametool.core import Point
from gametool.tatari_assets import TatariReference


class CampaignCardCache:
    def __init__(self, root: Path, profile: str):
        self.directory = root / hashlib.sha256(profile.encode()).hexdigest()[:16]
        self.samples: dict[tuple[str, int, Literal["available", "checked"], str], np.ndarray] = {}
        manifest = self.directory / "index.json"
        if not manifest.is_file():
            return
        for entry in json.loads(manifest.read_text(encoding="utf-8")):
            image = cv2.imread(str(self.directory / entry["file"]))
            if image is not None and image.shape[:2] == (70, 70):
                self.samples[(entry["family"], entry["tier"], entry["state"], entry["element"])] = (
                    image
                )

    def remember(
        self,
        before: np.ndarray,
        after: np.ndarray,
        point: Point,
        tatari: TatariReference,
    ) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        for state, image in (("available", before), ("checked", after)):
            crop = image[point.y - 35 : point.y + 35, point.x - 35 : point.x + 35].copy()
            if crop.shape[:2] != (70, 70):
                continue
            key = (tatari.family.casefold(), tatari.tier, state, tatari.element)
            filename = hashlib.sha256(":".join(map(str, key)).encode()).hexdigest()[:16] + ".png"
            if not cv2.imwrite(str(self.directory / filename), crop):
                raise OSError(f"Could not save campaign card: {filename}")
            self.samples[key] = crop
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
        region = image[point.y - 42 : point.y + 42, point.x - 42 : point.x + 42]
        if region.shape[:2] != (84, 84):
            return None
        ranked: dict[str, tuple[float, int]] = {}
        for (family, tier, sample_state, sample_element), sample in self.samples.items():
            if sample_state != state or sample_element != element:
                continue
            scores = cv2.matchTemplate(region, sample, cv2.TM_CCOEFF_NORMED)
            score = float(np.nanmax(np.nan_to_num(scores, nan=-1.0, posinf=-1.0, neginf=-1.0)))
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
