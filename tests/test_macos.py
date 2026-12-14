from pathlib import Path

import cv2
from gametool.cli import main
from gametool.core import Rect
from gametool.desktop.adapters import AdbFrameSource
from gametool.desktop.macos import MacFrameSource, find_game_viewport


def test_mac_source_captures_game_window_and_keeps_adb_input_mapping():
    root = Path(__file__).resolve().parents[1]
    home = cv2.imread(str(root / "tests/fixtures/fishing_avd_home.png"))
    assert home is not None
    screenshot = cv2.imencode(".png", cv2.resize(home, (1080, 1920)))[1].tobytes()

    class Adb:
        def device_state(self):
            return "device"

        def screencap(self):
            return screenshot

    class Capture:
        def __init__(self):
            self.regions = []

        def grab(self, region):
            self.regions.append(region)
            return cv2.cvtColor(home, cv2.COLOR_BGR2BGRA)

        def close(self):
            pass

    capture = Capture()
    source = MacFrameSource(Adb(), capture=capture, window_locator=lambda: Rect(100, 50, 540, 960))
    source.start()
    frame = source.latest()
    source.stop()

    assert frame is not None
    assert frame.image.shape == (960, 540, 3)
    assert source.raw_width == 1080 and source.raw_height == 1920
    assert source.viewport == Rect(0, 0, 1080, 1920)
    assert capture.regions == [
        {"left": 100, "top": 50, "width": 540, "height": 960},
        {"left": 100, "top": 50, "width": 540, "height": 960},
    ]


def test_mac_source_locates_game_inside_emulator_window():
    root = Path(__file__).resolve().parents[1]
    window = cv2.imread(str(root / "tests/fixtures/fishing_mac_window.png"))
    reference = cv2.imread(str(root / "tests/fixtures/fishing_progress_avd.png"))
    assert window is not None and reference is not None

    rect = find_game_viewport(window, reference)

    assert 95 <= rect.x <= 110
    assert 30 <= rect.y <= 40
    assert 330 <= rect.w <= 345
    assert 590 <= rect.h <= 605


def test_cli_capture_uses_mac_source_and_writes_to_requested_path(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    home = (root / "tests/fixtures/fishing_avd_home.png").read_bytes()
    sources = []

    class Adb:
        def __init__(self, executable, serial):
            pass

        def device_state(self):
            return "device"

        def screencap(self):
            return home

        def zoom_out(self):
            pass

    class Source(AdbFrameSource):
        def __init__(self, adb):
            super().__init__(adb)
            sources.append(self)

    monkeypatch.setattr("gametool.cli.AdbClient", Adb)
    monkeypatch.setattr("gametool.desktop.macos.MacFrameSource", Source)
    output = tmp_path / "capture.png"

    result = main(
        [
            "capture",
            "--config",
            str(root / "config/fishing.yaml"),
            "--assets",
            str(root / "assets"),
            "--backend",
            "mac",
            "--output",
            str(output),
        ]
    )

    assert result == 0
    assert len(sources) == 1
    assert output.exists()
