import numpy as np
import pytest

from gametool.core import Point
from gametool.windows import (
    DxcamSource,
    PostMessageInput,
    SendInputInput,
    Viewport,
    select_viewport,
)


def test_window_locator_selects_portrait_game_child_over_toolbar():
    windows = [
        Viewport(1, "LDPlayer", 100, 100, 700, 1000),
        Viewport(2, "", 120, 130, 540, 960),
        Viewport(3, "", 660, 130, 60, 960),
    ]
    assert select_viewport(windows).hwnd == 2


def test_window_locator_selects_small_portrait_game_child():
    windows = [
        Viewport(1, "LDPlayer", 0, 0, 528, 682),
        Viewport(2, "", 103, 35, 336, 594),
    ]
    assert select_viewport(windows).hwnd == 2


def test_dxcam_source_crops_selected_viewport_and_normalizes():
    class Camera:
        def __init__(self):
            self.region = None
            self.new_frame_only = None

        def grab(self, region, new_frame_only):
            self.region = region
            self.new_frame_only = new_frame_only
            return np.zeros((1920, 1080, 3), np.uint8)

    viewport = Viewport(2, "", 120, 130, 1080, 1920)
    camera = Camera()
    source = DxcamSource(viewport, camera)
    source.start()
    frame = source.latest()
    assert frame is not None and frame.image.shape == (960, 540, 3)
    assert camera.region == (120, 130, 1200, 2050)
    assert camera.new_frame_only is False


def test_dxcam_source_waits_for_fresh_frames_in_capture_mode():
    class Camera:
        def __init__(self):
            self.started = None
            self.stopped = False
            self.calls = 0

        def start(self, region, target_fps):
            self.started = (region, target_fps)

        def get_latest_frame(self):
            self.calls += 1
            return np.full((960, 540, 3), self.calls, np.uint8)

        def stop(self):
            self.stopped = True

    camera = Camera()
    source = DxcamSource(Viewport(2, "", 120, 130, 540, 960), camera)
    source.start()
    first = source.latest()
    second = source.latest()
    source.stop()

    assert camera.started == ((120, 130, 660, 1090), 60)
    assert first is not None and second is not None
    assert first.image[0, 0, 0] == 1
    assert second.image[0, 0, 0] == 2
    assert camera.stopped


def test_dxcam_source_stops_if_emulator_window_moves(monkeypatch):
    class Camera:
        def grab(self, region, new_frame_only):
            return np.zeros((960, 540, 3), np.uint8)

    viewport = Viewport(2, "", 120, 130, 540, 960)
    positions = iter([viewport, Viewport(2, "", 150, 130, 540, 960)])
    now = [0.0]
    monkeypatch.setattr("gametool.windows.time.monotonic", lambda: now[0])
    source = DxcamSource(viewport, Camera(), locator=lambda: next(positions))
    source.start()
    assert source.latest() is not None
    now[0] = 0.1
    assert source.latest() is not None
    now[0] = 0.6
    with pytest.raises(RuntimeError, match="viewport changed"):
        source.latest()


def test_postmessage_maps_normalized_tap_to_child_client_coordinates():
    calls = []
    viewport = Viewport(2, "", 120, 130, 1080, 1920)
    controller = PostMessageInput(
        viewport,
        lambda hwnd, message, wparam, lparam: calls.append((hwnd, message, wparam, lparam)),
    )
    controller.tap(Point(270, 480))
    assert calls == [(2, 0x201, 1, (960 << 16) | 540), (2, 0x202, 0, (960 << 16) | 540)]


def test_sendinput_fallback_uses_windows_sendinput_api():
    class User32:
        def __init__(self):
            self.moves = []
            self.sent = 0

        def SetCursorPos(self, x, y):
            self.moves.append((x, y))
            return 1

        def SendInput(self, count, pointer, size):
            self.sent += 1
            return 1

    user32 = User32()
    SendInputInput(Viewport(2, "", 120, 130, 1080, 1920), user32=user32, delay_s=0).tap(
        Point(270, 480)
    )
    assert user32.moves == [(660, 1090)]
    assert user32.sent == 2
