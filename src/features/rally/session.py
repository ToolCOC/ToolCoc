from __future__ import annotations

from collections.abc import Callable
from typing import Any

from gametool.desktop.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.desktop.session import (
    DesktopControl,
    data_root,
    discover_ldplayer,
    find_ldplayer_windows,
    publish_worker_event,
    resource_root,
    write_log_event,
)
from gametool.desktop.window_binding import PinnedViewport
from gametool.desktop.windows import (
    PostMessageInput,
    WgcSource,
    locate_viewport,
)
from gametool.features.rally.runner import RallyEvent, RallyRunner
from gametool.features.rally.vision import RallyVision
from gametool.features.rally.windows import RallyWindowInput


def run_session_worker(control: DesktopControl, publish: Callable[[dict[str, Any]], None]) -> None:
    output = data_root() / "rally/output"
    stop = control.stop_event

    def emit(event: RallyEvent) -> None:
        payload = {
            "event": "rally_update",
            "kind": event.kind,
            "message": event.message,
            "joined": event.joined,
            "last_join_at": event.last_join_at.isoformat() if event.last_join_at else None,
            "capture_backend": source.last_backend,
        }
        write_log_event(output, payload)
        publish(payload)

    try:
        adb_path, serial, title = discover_ldplayer()
        windows = find_ldplayer_windows()
        if len(windows) != 1:
            raise ValueError("Cần đúng một cửa sổ LDPlayer để chạy Săn vàng.")
        viewport = locate_viewport(root_hwnd=windows[0].hwnd)
        locator = PinnedViewport(viewport)
        adb = AdbClient(str(adb_path), serial)
        fallback = AdbFrameSource(adb)
        source = WgcSource(viewport, locator=locator, fallback=fallback)
        controller = RallyWindowInput(
            source,
            locator,
            PostMessageInput(viewport, delay_s=0.01),
            AdbInput(adb, fallback),
            stop,
        )
        vision = RallyVision(resource_root() / "assets")
        publish({"event": "device", "title": title, "serial": serial})
        try:
            source.start()
            RallyRunner(source, controller, vision, stop=stop, emit=emit).run()
        finally:
            source.stop()
    except Exception as error:  # noqa: BLE001 - forward worker errors to Tk
        publish_worker_event(publish, output, {"event": "error", "reason": str(error)}, error)
    finally:
        publish({"event": "worker_done"})
