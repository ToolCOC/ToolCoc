import cv2
import numpy as np
from gametool.core import Frame, Rect
from gametool.vision.templates import (
    ColorClassifier,
    FrameNormalizer,
    TemplateDetector,
    TemplateMatcher,
    quality_metrics,
)


def test_normalizer_preserves_portrait_content_and_rejects_wrong_aspect():
    source = np.zeros((1920, 1080, 3), np.uint8)
    source[400:500, 200:300] = (0, 255, 0)
    normalized = FrameNormalizer().normalize(source)
    assert normalized.shape == (960, 540, 3)
    assert tuple(normalized[225, 125]) == (0, 255, 0)
    try:
        FrameNormalizer().normalize(np.zeros((960, 600, 3), np.uint8))
    except ValueError:
        pass
    else:
        assert False, "a stretched game frame must not be accepted"


def test_normalizer_extracts_centered_game_from_native_pixel_8a_frame():
    image = np.zeros((2400, 1080, 3), np.uint8)
    image[720:1680, 270:810] = (30, 150, 220)
    normalized, viewport = FrameNormalizer().normalize_with_viewport(image)
    assert normalized.shape == (960, 540, 3)
    assert viewport == Rect(270, 720, 540, 960)
    assert tuple(normalized[400, 300]) == (30, 150, 220)


def test_normalizer_preserves_full_9_by_20_game_without_stretching():
    image = np.full((2400, 1080, 3), (30, 150, 220), np.uint8)
    normalized, viewport = FrameNormalizer().normalize_with_viewport(image)
    assert normalized.shape == (1200, 540, 3)
    assert viewport == Rect(0, 0, 1080, 2400)


def test_normalizer_maps_standard_ldplayer_frame_to_tall_module_coordinates():
    image = np.zeros((1920, 1080, 3), np.uint8)
    image[1600:1760, 400:600] = (30, 150, 220)

    normalized, viewport = FrameNormalizer(
        height=1200, stretch_to_target=True
    ).normalize_with_viewport(image)

    assert normalized.shape == (1200, 540, 3)
    assert viewport == Rect(0, 0, 1080, 1920)
    assert tuple(normalized[1050, 250]) == (30, 150, 220)


def test_matcher_finds_scaled_crop_and_rejects_unrelated_frame():
    rng = np.random.default_rng(3)
    template = rng.integers(0, 256, (50, 90, 3), dtype=np.uint8)
    frame = np.zeros((960, 540, 3), np.uint8)
    frame[320:345, 180:225] = cv2.resize(template, (45, 25))
    matcher = TemplateMatcher(template, scales=[0.5], threshold=0.85)
    found = matcher.match(frame)
    assert found is not None
    assert (found.rect.x, found.rect.y, found.rect.w, found.rect.h) == (180, 320, 45, 25)
    assert matcher.match(np.zeros_like(frame)) is None


def test_matcher_scales_bottom_roi_on_full_9_by_20_frame():
    template = np.random.default_rng(91).integers(0, 256, (30, 100, 3), dtype=np.uint8)
    frame = np.zeros((1200, 540, 3), np.uint8)
    frame[1100:1130, 100:200] = template
    matcher = TemplateMatcher(template, [1.0], 0.9, roi=Rect(60, 840, 430, 120))
    match = matcher.match(frame)
    assert match is not None
    assert match.rect == Rect(100, 1100, 100, 30)


def test_quality_metrics_detect_blur_and_darkening():
    rng = np.random.default_rng(5)
    clean = rng.integers(0, 256, (80, 100, 3), dtype=np.uint8)
    blurred = cv2.GaussianBlur(clean, (0, 0), 2)
    dark = (clean * 0.5).astype(np.uint8)
    assert quality_metrics(blurred).sharpness < quality_metrics(clean).sharpness * 0.6
    assert quality_metrics(dark).brightness < quality_metrics(clean).brightness * 0.6


def test_detector_rejects_dark_or_blurred_match_even_when_score_passes():
    rng = np.random.default_rng(11)
    template = rng.integers(0, 256, (70, 100, 3), dtype=np.uint8)
    image = np.zeros((960, 540, 3), np.uint8)
    image[200:270, 100:200] = template
    detector = TemplateDetector(
        TemplateMatcher(template, [1.0], 0.8), sharpness_ratio_min=0.6, brightness_tolerance=0.15
    )
    assert detector.detect(Frame(image, 0, 1)) is not None
    dark = image.copy()
    dark[200:270, 100:200] = (template * 0.5).astype(np.uint8)
    assert detector.detect(Frame(dark, 0, 2)) is None
    blurred = image.copy()
    blurred[200:270, 100:200] = cv2.GaussianBlur(template, (0, 0), 2)
    assert detector.detect(Frame(blurred, 0, 3)) is None


def test_fill_color_gate_uses_color_reference_from_original_crop():
    rng = np.random.default_rng(12)
    template = np.full((55, 120, 3), (73, 205, 144), np.uint8)
    template[15:40, 30:90] = rng.integers(0, 256, (25, 60, 3), dtype=np.uint8)
    image = np.zeros((960, 540, 3), np.uint8)
    image[300:355, 200:320] = template
    detector = TemplateDetector(TemplateMatcher(template, [1.0], 0.8), fill_color_distance=12)
    assert detector.detect(Frame(image, 0, 1)) is not None
    tinted = image.copy()
    tinted[300:355, 200:320] = cv2.add(template, np.full_like(template, (60, 0, 0)))
    assert detector.detect(Frame(tinted, 0, 2)) is None


def test_color_classifier_uses_nearest_lab_and_pauses_for_unknown():
    image = np.zeros((960, 540, 3), np.uint8)
    image[700:725, 300:480] = (104, 225, 176)
    classifier = ColorClassifier(
        (300, 700, 180, 25), {"green": (104, 225, 176), "red": (50, 97, 212)}, min_pixels=300
    )
    assert classifier.classify(image).label == "green"
    image[700:725, 300:480] = (50, 97, 212)
    assert classifier.classify(image).label == "red"
    image[700:725, 300:480] = (0, 0, 0)
    assert classifier.classify(image).label is None


def test_color_classifier_can_follow_a_detected_button():
    image = np.zeros((960, 540, 3), np.uint8)
    image[760:790, 210:410] = (104, 225, 176)
    classifier = ColorClassifier((0, 0, 200, 30), {"green": (104, 225, 176)}, min_pixels=300)
    assert classifier.classify(image).label is None
    assert classifier.classify(image, (210, 760, 200, 30)).label == "green"


def test_text_mask_ignores_changed_background():
    template = np.zeros((30, 100, 3), np.uint8)
    template[8:22, 20:80] = np.random.default_rng(21).integers(
        120, 256, (14, 60, 1), dtype=np.uint8
    )
    image = np.zeros((960, 540, 3), np.uint8)
    image[300:330, 200:300] = (50, 30, 20)
    image[308:322, 220:280] = template[8:22, 20:80]
    matcher = TemplateMatcher(template, [1.0], 0.8, mask_mode="text")
    assert matcher.match(image).rect == Rect(200, 300, 100, 30)


def test_explain_reports_best_below_threshold_for_calibration():
    rng = np.random.default_rng(31)
    template = rng.integers(0, 256, (30, 50, 3), dtype=np.uint8)
    image = rng.integers(0, 256, (960, 540, 3), dtype=np.uint8)
    detector = TemplateDetector(TemplateMatcher(template, [1.0], 0.9))
    result = detector.explain(Frame(image, 0, 1))
    assert result.found is False
    assert result.match is not None
    assert 0 <= result.match.score < 0.9
    assert result.reason == "score below threshold"
