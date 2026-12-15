from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

import cv2
import numpy as np

PERCENT_PATTERN = re.compile(r"^(\d+)%(?:\+(\d+)%?)?$")


class UnknownGlyph(ValueError):
    pass


class GlyphNumberReader:
    def __init__(
        self,
        templates: dict[str, np.ndarray],
        min_score: float = 0.8,
        mode: Literal["white", "color"] = "white",
        *,
        variants: Sequence[tuple[str, np.ndarray]] = (),
    ):
        if not templates or not 0 <= min_score <= 1:
            raise ValueError("Glyph templates and valid score are required")
        self.min_score = min_score
        self.mode = mode
        self.templates = [
            (label, self._normalize(self._binary(image)))
            for label, image in (*templates.items(), *variants)
        ]

    def _binary(self, image: np.ndarray) -> np.ndarray:
        if image.ndim == 2:
            return (image > 170).astype(np.uint8)
        if self.mode == "color":
            hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
            return ((hsv[:, :, 1] >= 110) & (hsv[:, :, 2] >= 170)).astype(np.uint8)
        return (cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) > 170).astype(np.uint8)

    @staticmethod
    def _normalize(image: np.ndarray) -> np.ndarray:
        rows, columns = np.where(image > 0)
        if not len(rows):
            raise ValueError("Empty glyph")
        crop = image[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]
        return cv2.resize(crop, (24, 32), interpolation=cv2.INTER_NEAREST)

    def read(self, image: np.ndarray) -> str:
        binary = self._binary(image)
        occupied = np.any(binary > 0, axis=0)
        positions = np.flatnonzero(np.diff(np.r_[False, occupied, False]))
        if len(positions) == 0:
            raise UnknownGlyph("No glyph found")
        labels = []
        for start, end in positions.reshape(-1, 2):
            if end - start < 2:
                continue
            glyph = self._normalize(binary[:, start:end])
            label, score = max(
                (
                    (
                        label,
                        1.0 - float(np.abs(glyph.astype(float) - template.astype(float)).mean()),
                    )
                    for label, template in self.templates
                ),
                key=lambda item: item[1],
            )
            if score < self.min_score:
                raise UnknownGlyph(f"Unknown glyph at x={start}, score={score:.3f}")
            labels.append(label)
        if not labels:
            raise UnknownGlyph("No usable glyph found")
        return "".join(labels)

    def is_single_zero(self, image: np.ndarray) -> bool:
        return self.read(image) == "0"

    @staticmethod
    def total_percent(value: str) -> int:
        match = PERCENT_PATTERN.fullmatch(value.replace(" ", ""))
        if match is None:
            raise UnknownGlyph(f"Cannot parse win rate: {value}")
        return int(match.group(1)) + int(match.group(2) or 0)

    def should_fight(self, value: str) -> bool:
        return self.total_percent(value) > 40
