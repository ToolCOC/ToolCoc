from __future__ import annotations

import ctypes
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import numpy as np

from gametool.core import Frame, Point
from gametool.vision import FrameNormalizer


@dataclass(frozen=True)
class Viewport:
    hwnd: int
    title: str
    x: int
    y: int
    w: int
    h: int

    @property
    def region(self) -> tuple[int, int, int, int]:
        return self.x, self.y, self.x + self.w, self.y + self.h

    def client_point(self, point: Point) -> Point:
        return Point(round(point.x * self.w / 540), round(point.y * self.h / 960))

    def screen_point(self, point: Point) -> Point:
        client = self.client_point(point)
        return Point(self.x + client.x, self.y + client.y)


def select_viewport(candidates: list[Viewport]) -> Viewport:
    portrait = [
        item
        for item in candidates
        if item.w >= 300 and item.h >= 500 and abs(item.w / item.h - 540 / 960) <= 0.03
    ]
    if not portrait:
        raise ValueError("No 9:16 game viewport found in emulator window")
    return max(portrait, key=lambda item: item.w * item.h)


def locate_viewport(title_regex: str = "LDPlayer") -> Viewport:
    if sys.platform != "win32":
        raise RuntimeError("Window capture is available only on Windows")
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.SetProcessDPIAware()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    class _Rect(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class _Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumChildWindows.argtypes = [wintypes.HWND, callback_type, wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_Rect)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(_Point)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    roots: list[int] = []

    def _title(hwnd: int) -> str:
        size = user32.GetWindowTextLengthW(hwnd)
        buffer = ctypes.create_unicode_buffer(size + 1)
        user32.GetWindowTextW(hwnd, buffer, size + 1)
        return buffer.value

    def _root(hwnd: int, _parameter: int) -> bool:
        if user32.IsWindowVisible(hwnd) and re.search(title_regex, _title(hwnd), re.IGNORECASE):
            roots.append(hwnd)
        return True

    user32.EnumWindows(callback_type(_root), 0)
    if len(roots) != 1:
        raise ValueError(
            f"Expected one emulator window matching {title_regex!r}, found {len(roots)}"
        )
    candidates: list[Viewport] = []

    def _append(hwnd: int) -> None:
        rect, point = _Rect(), _Point(0, 0)
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return
        if not user32.ClientToScreen(hwnd, ctypes.byref(point)):
            return
        candidates.append(
            Viewport(
                hwnd, _title(hwnd), point.x, point.y, rect.right - rect.left, rect.bottom - rect.top
            )
        )

    _append(roots[0])

    def _child(hwnd: int, _parameter: int) -> bool:
        _append(hwnd)
        return True

    user32.EnumChildWindows(roots[0], callback_type(_child), 0)
    return select_viewport(candidates)


class DxcamSource:
    def __init__(
        self,
        viewport: Viewport,
        camera: Any | None = None,
        locator: Callable[[], Viewport] | None = None,
    ):
        self.viewport = viewport
        self.locator = locator
        if camera is None:
            if sys.platform != "win32":
                raise RuntimeError("dxcam is available only on Windows")
            import dxcam  # type: ignore[import-not-found]

            camera = dxcam.create(output_color="BGR")
        self.camera = camera
        self.normalizer = FrameNormalizer()
        self.raw_width = viewport.w
        self.raw_height = viewport.h
        self.index = 0
        self.running = False
        self.streaming = hasattr(camera, "get_latest_frame")
        self.last_viewport_check_at: float | None = None

    def start(self) -> None:
        if self.streaming:
            self.camera.start(region=self.viewport.region, target_fps=60)
        self.running = True

    def latest(self) -> Frame | None:
        if not self.running:
            return None
        now = time.monotonic()
        if self.locator is not None and (
            self.last_viewport_check_at is None or now - self.last_viewport_check_at >= 0.5
        ):
            if self.locator() != self.viewport:
                raise RuntimeError("Emulator viewport changed during capture")
            self.last_viewport_check_at = now
        image = (
            self.camera.get_latest_frame()
            if self.streaming
            else self.camera.grab(region=self.viewport.region, new_frame_only=False)
        )
        if image is None:
            raise RuntimeError("dxcam could not capture the emulator window")
        self.index += 1
        return Frame(self.normalizer.normalize(np.asarray(image)), time.monotonic(), self.index)

    def stop(self) -> None:
        self.running = False
        if self.streaming:
            self.camera.stop()


def _post_message(hwnd: int, message: int, wparam: int, lparam: int) -> None:
    if sys.platform != "win32":
        raise RuntimeError("PostMessage is available only on Windows")
    from ctypes import wintypes

    function = ctypes.WinDLL("user32", use_last_error=True).PostMessageW
    function.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    function.restype = wintypes.BOOL
    if not function(hwnd, message, wparam, lparam):
        raise OSError(ctypes.get_last_error(), "PostMessageW failed")


class PostMessageInput:
    def __init__(
        self,
        viewport: Viewport,
        post: Callable[[int, int, int, int], None] = _post_message,
        delay_s: float = 0,
    ):
        self.viewport, self.post, self.delay_s = viewport, post, delay_s

    def _send(self, message: int, wparam: int, point: Point) -> None:
        client = self.viewport.client_point(point)
        self.post(self.viewport.hwnd, message, wparam, (client.y << 16) | client.x)

    def tap(self, point: Point) -> None:
        self._send(0x201, 1, point)
        if self.delay_s:
            time.sleep(self.delay_s)
        self._send(0x202, 0, point)

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        self._send(0x201, 1, start)
        for step in range(1, 11):
            point = Point(
                round(start.x + (end.x - start.x) * step / 10),
                round(start.y + (end.y - start.y) * step / 10),
            )
            self._send(0x200, 1, point)
            time.sleep(duration_ms / 10000)
        self._send(0x202, 0, end)


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class _InputUnion(ctypes.Union):
    _fields_ = [("mouse", _MouseInput), ("keyboard", _KeyboardInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("data", _InputUnion)]


class LdPlayerZoom:
    def __init__(self, hwnd: int, user32: Any | None = None):
        if user32 is None and sys.platform != "win32":
            raise RuntimeError("LDPlayer zoom is available only on Windows")
        self.user32 = user32 or cast(Any, ctypes).WinDLL("user32", use_last_error=True)
        if user32 is None:
            from ctypes import wintypes

            self.user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            self.user32.GetAncestor.restype = wintypes.HWND
            self.user32.GetForegroundWindow.restype = wintypes.HWND
            self.user32.SetForegroundWindow.argtypes = [wintypes.HWND]
            self.user32.SetForegroundWindow.restype = wintypes.BOOL
            self.user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
            self.user32.SendInput.restype = ctypes.c_uint
        self.hwnd = self.user32.GetAncestor(hwnd, 2)
        if not self.hwnd:
            raise RuntimeError("Could not locate LDPlayer top-level window")

    def zoom_out(self) -> None:
        if self.user32.GetForegroundWindow() != self.hwnd:
            self.user32.SetForegroundWindow(self.hwnd)
        if self.user32.GetForegroundWindow() != self.hwnd:
            raise RuntimeError("Could not focus LDPlayer for zoom")
        events = (_Input * 2)(
            _Input(1, _InputUnion(keyboard=_KeyboardInput(0x74, 0, 0, 0, None))),
            _Input(1, _InputUnion(keyboard=_KeyboardInput(0x74, 0, 0x0002, 0, None))),
        )
        if self.user32.SendInput(2, events, ctypes.sizeof(_Input)) != 2:
            raise OSError(getattr(ctypes, "get_last_error", lambda: 0)(), "SendInput F5 failed")


class SendInputInput:
    def __init__(self, viewport: Viewport, user32: Any | None = None, delay_s: float = 0.02):
        if user32 is None and sys.platform != "win32":
            raise RuntimeError("SendInput is available only on Windows")
        self.viewport: Viewport = viewport
        self.user32: Any = user32 or cast(Any, ctypes).WinDLL("user32", use_last_error=True)
        if user32 is None:
            self.user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
            self.user32.SendInput.restype = ctypes.c_uint
            self.user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
            self.user32.SetCursorPos.restype = ctypes.c_bool
        self.delay_s = delay_s

    def _button(self, flags: int) -> None:
        payload = _Input(0, _InputUnion(mouse=_MouseInput(0, 0, 0, flags, 0, None)))
        if self.user32.SendInput(1, ctypes.byref(payload), ctypes.sizeof(payload)) != 1:
            raise OSError(getattr(ctypes, "get_last_error", lambda: 0)(), "SendInput failed")

    def tap(self, point: Point) -> None:
        screen = self.viewport.screen_point(point)
        if not self.user32.SetCursorPos(screen.x, screen.y):
            raise OSError(getattr(ctypes, "get_last_error", lambda: 0)(), "SetCursorPos failed")
        self._button(0x0002)
        if self.delay_s:
            time.sleep(self.delay_s)
        self._button(0x0004)

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        first = self.viewport.screen_point(start)
        if not self.user32.SetCursorPos(first.x, first.y):
            raise OSError(getattr(ctypes, "get_last_error", lambda: 0)(), "SetCursorPos failed")
        self._button(0x0002)
        for step in range(1, 11):
            point = Point(
                round(start.x + (end.x - start.x) * step / 10),
                round(start.y + (end.y - start.y) * step / 10),
            )
            screen = self.viewport.screen_point(point)
            self.user32.SetCursorPos(screen.x, screen.y)
            time.sleep(duration_ms / 10000)
        self._button(0x0004)
