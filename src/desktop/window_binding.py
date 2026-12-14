from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from dataclasses import dataclass, replace

from gametool.desktop.windows import Viewport


def _client_size(hwnd: int) -> tuple[int, int]:
    """Check the selected client without enumerating windows or tracking screen position."""
    if sys.platform != "win32":
        raise RuntimeError("Window capture is available only on Windows")
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    root = user32.GetAncestor(hwnd, 2)
    rect = wintypes.RECT()
    if not root or user32.IsIconic(root) or not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return 0, 0
    return rect.right, rect.bottom


@dataclass(frozen=True)
class PinnedViewport:
    """Track one WGC client by handle. Screen coordinates are irrelevant to PostMessage."""

    viewport: Viewport
    client_size: Callable[[int], tuple[int, int]] = _client_size

    def __call__(self) -> Viewport:
        width, height = self.client_size(self.viewport.hwnd)
        return replace(self.viewport, w=width, h=height)
