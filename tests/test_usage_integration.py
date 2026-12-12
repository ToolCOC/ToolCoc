from __future__ import annotations

import queue
import threading
from pathlib import Path
from typing import Any

from gametool import gui


def test_gui_tracks_module_only_after_preflight(tmp_path: Path, monkeypatch: Any) -> None:
    recorded: list[tuple[str, bool] | str] = []
    window = gui.GameToolWindow.__new__(gui.GameToolWindow)
    window.active_module = "cozy_farm"
    window._cozy_scheduled = True
    window.messages = queue.Queue()
    monkeypatch.setattr(gui, "data_root", lambda: tmp_path)
    monkeypatch.setattr(
        gui,
        "track_module_started",
        lambda module, *, scheduled=False: recorded.append((module, scheduled)),
    )

    def unavailable() -> None:
        raise RuntimeError("LDPlayer unavailable")

    monkeypatch.setattr(gui, "discover_ldplayer", unavailable)
    window._start_checked_worker(lambda: recorded.append("worker"), "test", threading.Event())
    window.worker.join(timeout=2)
    assert recorded == []
    assert window.messages.get_nowait()["event"] == "preflight_error"

    class Adb:
        def __init__(self, path: str, serial: str) -> None:
            pass

        def framebuffer_size(self) -> tuple[int, int]:
            return 1080, 1920

        def display_density(self) -> int:
            return 480

    monkeypatch.setattr(gui, "discover_ldplayer", lambda: (Path("adb"), "serial", "title"))
    monkeypatch.setattr(gui, "AdbClient", Adb)
    window._start_checked_worker(lambda: recorded.append("worker"), "test", threading.Event())
    window.worker.join(timeout=2)
    assert recorded == [("cozy_farm", True), "worker"]
