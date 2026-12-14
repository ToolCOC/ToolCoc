from __future__ import annotations

from pathlib import Path

from gametool.core import Rect
from gametool.vision.templates import TemplateDetector, TemplateMatcher


def make_close_button_detector(asset_root: Path, roi: Rect) -> TemplateDetector:
    return TemplateDetector(
        TemplateMatcher.from_file(
            asset_root / "common/btn_close.png",
            [0.9, 1.0, 1.1],
            0.85,
            mask_path=asset_root / "common/btn_close_mask.png",
            roi=roi,
        )
    )
