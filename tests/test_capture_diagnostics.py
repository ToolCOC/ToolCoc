import json
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from gametool.cli import main
from gametool.core import DetectionResult, Frame, Match, Rect
from gametool.desktop import capture_diagnostics
from gametool.desktop.adapters import AdbFrameSource
from gametool.desktop.macos import MacFrameSource
from gametool.desktop.windows import DxcamSource, Viewport


def test_capture_sources_identify_backend_for_shared_session_log():
    adb = SimpleNamespace()
    assert AdbFrameSource(adb).last_backend == "adb"
    assert MacFrameSource(adb, capture=SimpleNamespace()).last_backend == "mac"
    assert (
        DxcamSource(Viewport(1, "LDPlayer", 0, 0, 540, 960), camera=SimpleNamespace()).last_backend
        == "dxcam"
    )


def test_capture_trace_saves_recent_frames_and_detector_reasons(tmp_path: Path):
    class Detector:
        matcher = SimpleNamespace(threshold=0.82)

        def explain(self, frame: Frame) -> DetectionResult:
            return DetectionResult(
                False, Match(0.74, Rect(10, 20, 30, 40)), "score below threshold"
            )

    runner = SimpleNamespace(
        screens={"init": {"detectors": [Detector()]}},
        interrupts=[],
        waiting_screen="init",
        preferred_screen="init",
        last_clicked_screen="start",
    )
    source = SimpleNamespace(
        last_backend="wgc", last_capture_reason="wgc_frame", raw_width=540, raw_height=960
    )
    trace = capture_diagnostics.CaptureTrace(tmp_path, max_frames=2)
    for index in range(1, 4):
        frame = Frame(np.full((960, 540, 3), index, np.uint8), float(index), index)
        trace.record(frame, source, 12.5, captured_at=float(index) + 0.02)
    trace.add_event({"event": "click", "screen": "start"})

    path = trace.save("unknown screen timeout", runner)
    report = json.loads((path / "trace.json").read_text(encoding="utf-8"))

    assert [item["index"] for item in report["frames"]] == [2, 3]
    assert report["frames"][-1]["backend"] == "wgc"
    assert report["frames"][-1]["age_ms"] == 20.0
    assert report["frames"][-1]["events"] == [{"event": "click", "screen": "start"}]
    assert report["detection"]["screens"]["init"][0] == {
        "found": False,
        "score": 0.74,
        "threshold": 0.82,
        "reason": "score below threshold",
        "rect": [10, 20, 30, 40],
    }
    assert cv2.imread(str(path / report["frames"][-1]["image"])) is not None


def test_capture_monitor_keeps_backend_changes_in_failure_trace(tmp_path: Path):
    trace = capture_diagnostics.CaptureTrace(tmp_path)
    monitor = capture_diagnostics.CaptureMonitor(trace)
    source = SimpleNamespace(last_backend="wgc", last_capture_reason="wgc_frame")
    image = np.zeros((960, 540, 3), np.uint8)

    monitor.observe(Frame(image, 1.0, 1), source, 15.0)
    source.last_backend = "adb"
    source.last_capture_reason = "wgc_timeout"
    monitor.observe(Frame(image, 2.0, 2), source, 547.0)
    path = trace.save("capture failed")
    frames = json.loads((path / "trace.json").read_text())["frames"]

    assert [frame["backend"] for frame in frames] == ["wgc", "adb"]
    assert frames[1]["events"][0]["kind"] == "backend_changed"
    assert frames[1]["events"][0]["reason"] == "wgc_timeout"


def test_capture_trace_marks_frame_arriving_before_click(tmp_path: Path):
    trace = capture_diagnostics.CaptureTrace(tmp_path)
    frame = Frame(np.zeros((960, 540, 3), np.uint8), 10.0, 1)

    metadata = trace.record(
        frame, SimpleNamespace(last_backend="adb"), 100.0, captured_at=12.0, click_at=11.0
    )

    assert metadata["post_click_ms"] == -1000.0
    assert metadata["age_ms"] == 2000.0


def test_capture_trace_uses_distinct_directories_and_standard_json(tmp_path: Path):
    trace = capture_diagnostics.CaptureTrace(tmp_path)
    trace.record(
        Frame(np.zeros((960, 540, 3), np.uint8), 1.0, 1),
        SimpleNamespace(last_backend="wgc"),
        10.0,
        captured_at=1.1,
    )
    runner = SimpleNamespace(
        screens={},
        interrupts=[],
        progress=SimpleNamespace(
            observe=lambda image: None,
            bar=SimpleNamespace(
                threshold=0.82, best=lambda image: Match(0.70, Rect(90, 480, 20, 20))
            ),
        ),
        result=SimpleNamespace(claim_point=lambda image: None, dismiss_point=lambda image: None),
        predictor=SimpleNamespace(direction=None, uncertainty=float("inf")),
    )

    first = trace.save("first", runner)
    second = trace.save("second", runner)

    assert first != second
    assert json.loads((first / "trace.json").read_text())["reason"] == "first"
    assert (
        json.loads((second / "trace.json").read_text(), parse_constant=lambda value: 1 / 0)[
            "detection"
        ]["fishing"]["predictor_uncertainty"]
        == "inf"
    )
    assert (
        json.loads((second / "trace.json").read_text())["detection"]["fishing"]["progress_reason"]
        == "progress cap below threshold"
    )


def test_diagnose_trace_replays_saved_windows_frame_on_mac(tmp_path: Path, capsys):
    root = Path(__file__).resolve().parents[1]
    trace = capture_diagnostics.CaptureTrace(tmp_path)
    trace.record(
        Frame(np.zeros((960, 540, 3), np.uint8), 1.0, 1),
        SimpleNamespace(last_backend="wgc"),
        12.0,
        captured_at=1.02,
    )
    directory = trace.save("unknown screen timeout")

    result = main(
        [
            "diagnose-trace",
            "--trace",
            str(directory),
            "--config",
            str(root / "config/fishing.yaml"),
            "--assets",
            str(root / "assets"),
        ]
    )

    assert result == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unknown screen timeout"
    assert report["frames"][0]["backend"] == "wgc"
    assert "init" in report["frames"][0]["detection"]["screens"]
