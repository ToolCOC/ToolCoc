import sys
from types import SimpleNamespace

import numpy as np
import pytest

from gametool import windows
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


def test_window_locator_ignores_portrait_ldplayer_chrome():
    windows = [
        Viewport(1, "LDPlayer", 0, 0, 540, 931),
        Viewport(2, "", 0, 36, 503, 895),
    ]

    assert select_viewport(windows).hwnd == 2


def test_window_locator_requires_game_child_when_root_looks_portrait():
    windows = [Viewport(1, "LDPlayer", 0, 0, 540, 931)]

    with pytest.raises(ValueError, match="game viewport"):
        select_viewport(windows)


def test_dxcam_selects_monitor_containing_ldplayer_and_uses_local_coordinates(monkeypatch):
    class Output:
        attached_to_desktop = True

        def __init__(self, left: int, top: int, right: int, bottom: int):
            self.desc = SimpleNamespace(
                DesktopCoordinates=SimpleNamespace(left=left, top=top, right=right, bottom=bottom)
            )

        def update_desc(self):
            pass

    outputs = [[Output(0, 0, 1920, 1080), Output(1920, 0, 3840, 1080)]]
    viewport = Viewport(2, "", 2000, 100, 400, 700)

    class Camera:
        def __init__(self, output_idx):
            self.output_idx = output_idx
            self.started = None

        def start(self, region, target_fps):
            if not (0 <= region[0] < region[2] <= 1920 and 0 <= region[1] < region[3] <= 1080):
                raise ValueError("Invalid Region: Region should be in 1920x1080")
            self.started = (region, target_fps)

        def get_latest_frame(self):
            return np.zeros((700, 400, 3), np.uint8)

        def stop(self):
            pass

    fake_dxcam = SimpleNamespace(create=lambda **kwargs: Camera(kwargs["output_idx"]))
    fake_dxcam.__factory = SimpleNamespace(outputs=outputs)
    monkeypatch.setitem(sys.modules, "dxcam", fake_dxcam)
    monkeypatch.setattr("gametool.windows.sys.platform", "win32")

    source = DxcamSource(viewport)
    source.start()

    assert source.camera.output_idx == 1
    assert source.camera.started == ((80, 100, 480, 800), 60)
    source.stop()


def test_dxcam_explains_when_ldplayer_is_not_fully_on_one_monitor(monkeypatch):
    class Output:
        attached_to_desktop = True
        desc = SimpleNamespace(
            DesktopCoordinates=SimpleNamespace(left=0, top=0, right=1920, bottom=1080)
        )

        def update_desc(self):
            pass

    viewport = Viewport(2, "", 1600, 300, 400, 700)
    fake_dxcam = SimpleNamespace(create=lambda **kwargs: object())
    fake_dxcam.__factory = SimpleNamespace(outputs=[[Output()]])
    monkeypatch.setitem(sys.modules, "dxcam", fake_dxcam)
    monkeypatch.setattr("gametool.windows.sys.platform", "win32")

    with pytest.raises(ValueError, match="fully inside one display"):
        DxcamSource(viewport)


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


def test_wgc_captures_ldplayer_window_and_crops_game_client(monkeypatch):
    class Capture:
        def __init__(self, **kwargs):
            self.options = kwargs
            self.handlers = {}

        def event(self, handler):
            self.handlers[handler.__name__] = handler
            return handler

        def start_free_threaded(self):
            image = np.zeros((990, 570, 4), np.uint8)
            image[10:970, 10:550, :3] = (17, 34, 51)
            self.handlers["on_frame_arrived"](SimpleNamespace(frame_buffer=image), None)
            image[:] = 0
            return SimpleNamespace(stop=lambda: None, wait=lambda: None, is_finished=lambda: False)

    viewport = Viewport(2, "", 100, 100, 540, 960)
    captures = []

    def make_capture(**kwargs):
        capture = Capture(**kwargs)
        captures.append(capture)
        return capture

    monkeypatch.setattr(
        windows,
        "_window_capture_geometry",
        lambda selected: windows.WindowCaptureGeometry(1, (90, 90, 660, 1080), (90, 90, 660, 1080)),
        raising=False,
    )
    monkeypatch.setitem(
        sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=make_capture)
    )

    source = windows.WgcSource(viewport)
    source.start()
    frame = source.latest()

    assert captures[0].options["window_hwnd"] == 1
    assert frame is not None and frame.image.shape == (960, 540, 3)
    assert tuple(frame.image[100, 100]) == (17, 34, 51)
    source.stop()
    source.start()
    assert source.latest().index == 2
    assert len(captures) == 2
    source.stop()


def test_wgc_rejects_frame_whose_geometry_cannot_locate_game(monkeypatch):
    class Capture:
        def __init__(self, **kwargs):
            self.handlers = {}

        def event(self, handler):
            self.handlers[handler.__name__] = handler

        def start_free_threaded(self):
            image = np.zeros((900, 500, 4), np.uint8)
            self.handlers["on_frame_arrived"](SimpleNamespace(frame_buffer=image), None)
            return SimpleNamespace(stop=lambda: None, wait=lambda: None, is_finished=lambda: False)

    monkeypatch.setattr(
        windows,
        "_window_capture_geometry",
        lambda selected: windows.WindowCaptureGeometry(1, (90, 90, 660, 1080), (90, 90, 660, 1080)),
        raising=False,
    )
    monkeypatch.setitem(sys.modules, "windows_capture", SimpleNamespace(WindowsCapture=Capture))
    source = windows.WgcSource(Viewport(2, "", 100, 100, 540, 960))
    source.start()

    with pytest.raises(RuntimeError, match="capture size"):
        source.latest()
    source.stop()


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
