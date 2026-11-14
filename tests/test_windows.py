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


def test_dxcam_source_stops_if_emulator_window_moves():
    class Camera:
        def grab(self, region, new_frame_only):
            return np.zeros((960, 540, 3), np.uint8)

    viewport = Viewport(2, "", 120, 130, 540, 960)
    positions = iter([viewport, Viewport(2, "", 150, 130, 540, 960)])
    source = DxcamSource(viewport, Camera(), locator=lambda: next(positions))
    source.start()
    assert source.latest() is not None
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
