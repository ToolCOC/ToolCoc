from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from gametool.core import Frame, Match, Rect
from gametool.glyph import UnknownGlyph
from gametool.vision import TemplateDetector, TemplateMatcher


def make_plant_badge_detector(asset_root: Path) -> TemplateDetector:
    return TemplateDetector(
        TemplateMatcher.from_file(
            asset_root / "cozy_farm/icon_plant.png",
            [0.55, 0.6, 0.65, 0.7, 0.8, 0.9, 0.9375, 1.0, 1.1],
            0.78,
            roi=Rect(20, 130, 500, 810),
        )
    )


def make_supported_detector(asset_root: Path) -> TemplateDetector:
    return TemplateDetector(
        TemplateMatcher.from_file(
            asset_root / "cozy_farm/status_supported.png",
            [0.9, 1.0, 1.1],
            0.86,
            mask_path=asset_root / "cozy_farm/status_supported_mask.png",
            roi=Rect(135, 690, 270, 100),
        )
    )


@dataclass(frozen=True)
class GrowthPanel:
    percentage: int
    support: Match
    name_signature: np.ndarray


class GrowthNumberReader:
    def __init__(self, asset_root: Path):
        self.templates: dict[int, list[np.ndarray]] = {digit: [] for digit in range(10)}
        for digit in range(10):
            for font in (
                cv2.FONT_HERSHEY_SIMPLEX,
                cv2.FONT_HERSHEY_DUPLEX,
                cv2.FONT_HERSHEY_COMPLEX,
                cv2.FONT_HERSHEY_TRIPLEX,
            ):
                for scale in (0.6, 0.7, 0.8, 0.9, 1.0):
                    for thickness in (1, 2, 3):
                        canvas = np.zeros((60, 50), np.uint8)
                        cv2.putText(
                            canvas,
                            str(digit),
                            (5, 45),
                            font,
                            scale,
                            255,
                            thickness,
                            cv2.LINE_AA,
                        )
                        self.templates[digit].append(
                            self._normalize((canvas > 170).astype(np.uint8))
                        )
            path = asset_root / f"cozy_farm/growth_glyph_{digit}.png"
            if path.exists():
                image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if image is None:
                    raise FileNotFoundError(path)
                self.templates[digit].append(self._normalize((image > 170).astype(np.uint8)))
        self.plus_templates = []
        for scale in (0.6, 0.7, 0.8, 0.9, 1.0):
            for thickness in (1, 2, 3):
                canvas = np.zeros((60, 50), np.uint8)
                cv2.putText(
                    canvas,
                    "+",
                    (5, 45),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    scale,
                    255,
                    thickness,
                    cv2.LINE_AA,
                )
                self.plus_templates.append(self._normalize((canvas > 170).astype(np.uint8)))
        plus_path = asset_root / "cozy_farm/growth_glyph_plus.png"
        plus_image = cv2.imread(str(plus_path), cv2.IMREAD_GRAYSCALE)
        if plus_image is None:
            raise FileNotFoundError(plus_path)
        self.plus_templates.append(self._normalize((plus_image > 170).astype(np.uint8)))

    @staticmethod
    def _normalize(image: np.ndarray) -> np.ndarray:
        rows, columns = np.where(image > 0)
        if not len(rows):
            raise UnknownGlyph("Empty growth glyph")
        crop = image[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]
        return cv2.resize(crop, (24, 32), interpolation=cv2.INTER_NEAREST)

    def read(self, image: np.ndarray) -> int:
        if image.ndim != 3 or image.shape[2] != 3:
            raise UnknownGlyph("Invalid growth percentage region")
        binary = (cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) > 175).astype(np.uint8)
        intervals = np.flatnonzero(
            np.diff(np.r_[False, np.any(binary > 0, axis=0), False])
        ).reshape(-1, 2)
        if not 3 <= len(intervals) <= 6:
            raise UnknownGlyph("Growth percentage not found")
        plus = self._normalize(binary[:, intervals[0, 0] : intervals[0, 1]])
        if (
            max(
                1.0 - float(np.abs(plus.astype(float) - sample.astype(float)).mean())
                for sample in self.plus_templates
            )
            < 0.78
        ):
            raise UnknownGlyph("Growth plus sign missing")
        digit_widths = intervals[1:-1, 1] - intervals[1:-1, 0]
        if intervals[-1, 1] - intervals[-1, 0] <= max(digit_widths) * 1.15:
            raise UnknownGlyph("Growth percentage symbol missing")
        digits = []
        for start, end in intervals[1:-1]:
            glyph = self._normalize(binary[:, start:end])
            scores = sorted(
                (
                    (
                        max(
                            1.0 - float(np.abs(glyph.astype(float) - sample.astype(float)).mean())
                            for sample in samples
                        ),
                        digit,
                    )
                    for digit, samples in self.templates.items()
                ),
                reverse=True,
            )
            if scores[0][0] < 0.76 or scores[0][0] - scores[1][0] < 0.06:
                raise UnknownGlyph(f"Uncertain growth digit at x={start}")
            digits.append(str(scores[0][1]))
        return int("".join(digits))


class GrowthPanelReader:
    def __init__(self, asset_root: Path):
        self.label = TemplateDetector(
            TemplateMatcher.from_file(
                asset_root / "cozy_farm/growth_label.png",
                [0.9, 1.0, 1.1],
                0.85,
                roi=Rect(40, 540, 235, 120),
            )
        )
        self.support = TemplateDetector(
            TemplateMatcher.from_file(
                asset_root / "cozy_farm/btn_growth_support.png",
                [0.9, 1.0, 1.1],
                0.86,
                roi=Rect(130, 650, 280, 150),
            )
        )
        self.number = GrowthNumberReader(asset_root)

    @staticmethod
    def same_name(first: np.ndarray, second: np.ndarray) -> bool:
        if first.shape != second.shape or first.shape != (70, 275):
            return False
        return float(np.count_nonzero(first != second) / first.size) <= 0.12

    @staticmethod
    def _name_signature(image: np.ndarray, scale: float) -> np.ndarray:
        x = round(270 + (60 - 270) * scale)
        y = round(600 + (75 - 600) * scale)
        width, height = round(275 * scale), round(70 * scale)
        region = Rect(x, y, width, height).crop(image)
        if region.shape != (height, width, 3):
            raise UnknownGlyph("Tatari name outside frame")
        light = region.min(axis=2) > 170
        neutral = region.max(axis=2).astype(np.int16) - region.min(axis=2) < 80
        signature: np.ndarray = cv2.resize(
            (light & neutral).astype(np.uint8), (275, 70), interpolation=cv2.INTER_NEAREST
        )
        if np.count_nonzero(signature) < 100:
            raise UnknownGlyph("Tatari name unreadable")
        return signature

    def read(self, frame: Frame) -> GrowthPanel | None:
        label = self.label.detect(frame)
        if label is None:
            return None
        support = self.support.detect(frame)
        if support is None:
            return None
        scale = (0.9, 1.0, 1.1)[label.variant]
        width, height = round(90 * scale), round(40 * scale)
        rate_region = Rect(
            label.rect.x + round(208 * scale),
            label.rect.y + round(6 * scale),
            width,
            height,
        ).crop(frame.image)
        if rate_region.shape != (height, width, 3):
            raise UnknownGlyph("Growth percentage outside frame")
        return GrowthPanel(
            self.number.read(rate_region),
            support,
            self._name_signature(frame.image, scale),
        )
