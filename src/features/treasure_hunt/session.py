from collections.abc import Callable
from threading import Event
from time import monotonic

import cv2
from gametool.core import FrameSource
from gametool.desktop.session import find_ldplayer_windows
from gametool.desktop.window_binding import PinnedViewport
from gametool.desktop.windows import WgcSource, locate_viewport
from gametool.features.treasure_hunt.vision import BoardTracker


def open_source() -> FrameSource:
    windows = find_ldplayer_windows()
    if len(windows) != 1:
        raise ValueError("Cần mở đúng một cửa sổ LDPlayer.")
    viewport = locate_viewport(root_hwnd=windows[0].hwnd)
    return WgcSource(
        viewport,
        locator=PinnedViewport(viewport),
        frame_wait_s=0.08,
        restart_after_s=8.0,
    )


def track(
    source: FrameSource,
    size: int,
    stop: Event,
    publish: Callable[[tuple[str, ...] | None], None],
) -> None:
    tracker = BoardTracker(size)
    try:
        source.start()
        while not stop.is_set():
            frame = source.latest()
            now = monotonic()
            if frame is None:
                changed = tracker.tick(now)
            else:
                image = frame.image
                if image.shape[1] > 540:
                    image = cv2.resize(
                        image,
                        (540, round(image.shape[0] * 540 / image.shape[1])),
                        interpolation=cv2.INTER_AREA,
                    )
                changed = tracker.observe(tracker.read(image), now)
            if changed:
                publish(tracker.published)
    finally:
        source.stop()
