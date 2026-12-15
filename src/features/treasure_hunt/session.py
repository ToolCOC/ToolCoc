from collections.abc import Callable
from dataclasses import replace
from threading import Event
from time import monotonic

import cv2
from gametool.core import FrameSource
from gametool.desktop.session import find_ldplayer_windows, resource_root
from gametool.desktop.window_binding import PinnedViewport
from gametool.desktop.windows import WgcSource, WindowGeometryError, locate_viewport
from gametool.features.treasure_hunt.vision import (
    BoardObservation,
    StableBoard,
    read_board,
    stage_reader,
)


def merge_reveals(
    previous: BoardObservation | None,
    current: BoardObservation,
) -> BoardObservation:
    if (
        previous is None
        or current.stage is None
        or previous.stage != current.stage
        or len(current.cells) != len(previous.cells)
        or any(
            old != "unknown" and new == "unknown" for old, new in zip(previous.cells, current.cells)
        )
        or (current.item_set is not None and previous.item_set != current.item_set)
        or (current.remaining is not None and previous.remaining != current.remaining)
    ):
        return current
    patches = dict(previous.patches)
    patches.update(current.patches)
    changed_sources = {a for a, b in current.joined if current.cells[b] == "unknown"}
    joined = {
        (a, b)
        for a, b in previous.joined
        if current.cells[b] == "hit" or (current.cells[b] == "unknown" and a not in changed_sources)
    }
    joined.update(current.joined)
    return replace(
        current,
        item_set=current.item_set if current.item_set is not None else previous.item_set,
        remaining=current.remaining if current.remaining is not None else previous.remaining,
        cells=tuple(
            "hit" if old == "hit" else new for old, new in zip(previous.cells, current.cells)
        ),
        patches=tuple(patches.items()),
        joined=tuple(sorted(joined)),
    )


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
    publish: Callable[[BoardObservation | None], None],
    *,
    reopen: Callable[[], FrameSource] | None = None,
) -> None:
    tracker = StableBoard[BoardObservation]()
    digits = stage_reader(resource_root() / "assets")
    seen: BoardObservation | None = None
    recovery_deadline: float | None = None
    try:
        source.start()
        while not stop.is_set():
            try:
                frame = source.latest()
            except WindowGeometryError:
                if reopen is None:
                    raise
                now = monotonic()
                if recovery_deadline is None:
                    recovery_deadline = now + 8
                elif now >= recovery_deadline:
                    raise
                source.stop()
                tracker = StableBoard[BoardObservation]()
                publish(None)
                while not stop.wait(0.25):
                    try:
                        source = reopen()
                        source.start()
                    except (ValueError, WindowGeometryError, OSError):
                        source.stop()
                        if monotonic() >= recovery_deadline:
                            raise
                    else:
                        break
                continue
            now = monotonic()
            if frame is None:
                changed = tracker.tick(now)
            else:
                recovery_deadline = None
                image = frame.image
                if image.shape[1] > 540:
                    image = cv2.resize(
                        image,
                        (540, round(image.shape[0] * 540 / image.shape[1])),
                        interpolation=cv2.INTER_AREA,
                    )
                observation = read_board(image, size, digits)
                if observation is not None:
                    if observation.stage is None and seen is not None and seen.stage is not None:
                        observation = None
                    else:
                        observation = merge_reveals(seen, observation)
                changed = tracker.observe(observation, now)
            if changed:
                if tracker.published is not None:
                    seen = tracker.published
                    size = int(len(seen.cells) ** 0.5)
                publish(tracker.published)
    finally:
        source.stop()
