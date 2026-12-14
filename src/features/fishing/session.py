from __future__ import annotations

import sys
import traceback
from collections.abc import Callable
from typing import Any

from gametool.core import InputController
from gametool.desktop.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.desktop.session import (
    DesktopControl,
    DisplayConfigurationError,
    data_root,
    discover_ldplayer,
    find_ldplayer_windows,
    publish_worker_event,
    resource_root,
    run_repeated_sessions,
    run_session,
    wait_for_start,
)
from gametool.desktop.window_binding import PinnedViewport
from gametool.desktop.windows import (
    PostMessageInput,
    WgcSource,
    WindowOrAdbInput,
    locate_viewport,
)
from gametool.features.artifact_adventure.compile import compile_runner
from gametool.features.artifact_adventure.engine import ClickGate, Runner
from gametool.features.fishing.runner import FishingBaitBudget, FishingBaitReader, FishingRunner


def run_session_worker(control: DesktopControl, publish: Callable[[dict[str, Any]], None]) -> None:
    output = data_root() / "fishing/output"
    home_confirmed = False

    def emit(event: dict[str, Any]) -> None:
        nonlocal home_confirmed
        if event["event"] == "session_end":
            home_confirmed = event.get("reason") == "returned_to_home"
        publish_worker_event(publish, output, event)

    try:
        adb_path, serial, title = discover_ldplayer()
        settings = control.settings()
        bait_budget = FishingBaitBudget(FishingBaitReader(), settings.bait_stop_at)
        emit({"event": "device", "title": title, "serial": serial})
        adb = AdbClient(str(adb_path), serial)
        density = adb.display_density()
        fast_capture = sys.platform == "win32"
        source: AdbFrameSource | WgcSource
        controller: InputController
        if fast_capture:
            windows = find_ldplayer_windows()
            if len(windows) != 1:
                raise ValueError(f"Expected one running LDPlayer window, found {len(windows)}")
            viewport = locate_viewport(root_hwnd=windows[0].hwnd)
            fallback = AdbFrameSource(adb)
            source = WgcSource(viewport, locator=PinnedViewport(viewport), fallback=fallback)
            controller = WindowOrAdbInput(
                source, PostMessageInput(viewport, delay_s=0.01), AdbInput(adb, fallback)
            )
        else:
            source = AdbFrameSource(adb)
            controller = AdbInput(adb, source)
        base = resource_root()
        click_gate: ClickGate | None = None

        def make_runner() -> Runner:
            nonlocal click_gate
            runner = compile_runner(
                base / "config/fishing.yaml",
                base / "assets",
                adb,
                source,
                control,
                controller=controller,
            )
            if click_gate is None:
                click_gate = runner.input.gate
            else:
                runner.input.gate = click_gate
            if isinstance(runner, FishingRunner):
                runner.bait_budget = bait_budget
            return runner

        def run_once() -> str:
            nonlocal home_confirmed
            home_confirmed = False
            try:
                return run_session(
                    source,
                    make_runner,
                    control,
                    emit,
                    output,
                    density,
                    verify_resolution=not fast_capture,
                    manage_source=False,
                )
            except Exception:
                source.stop()
                source.start()
                raise

        def wait_until_ready() -> bool:
            nonlocal home_confirmed
            if home_confirmed:
                home_confirmed = False
                return True
            try:
                return wait_for_start(
                    source,
                    make_runner,
                    control,
                    verify_resolution=not fast_capture,
                    output=output,
                    emit=emit,
                    manage_source=False,
                )
            except Exception:
                source.stop()
                source.start()
                raise

        source.start()
        try:
            run_repeated_sessions(
                run_once,
                wait_until_ready,
                control,
                emit,
                max_consecutive_failures=2,
            )
        finally:
            source.stop()
    except DisplayConfigurationError as error:
        publish({"event": "preflight_error", "reason": str(error)})
    except Exception as error:  # noqa: BLE001 - surface worker failures in the GUI
        publish_worker_event(
            publish,
            output,
            {"event": "error", "reason": str(error), "traceback": traceback.format_exc()},
            error,
        )
    finally:
        publish({"event": "worker_done"})
