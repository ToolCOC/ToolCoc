from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import cast

from gametool.config import compile_flow, load_flow
from gametool.core import InputController
from gametool.desktop.adapters import AdbClient, AdbFrameSource, AdbInput
from gametool.desktop.session import (
    DesktopControl,
    StopAwareInput,
)
from gametool.desktop.windows import (
    WgcSource,
)
from gametool.features.artifact_adventure.engine import ClickGate, GatedInput, RealClock, Runner


def compile_runner(
    flow_path: Path,
    template_root: Path,
    adb: AdbClient,
    source: AdbFrameSource | WgcSource,
    control: DesktopControl,
    text_value: str | None = None,
    zoom_out: Callable[[], None] | None = None,
    controller: InputController | None = None,
) -> Runner:
    flow = load_flow(flow_path, template_root)
    clock = RealClock()
    gate = ClickGate(
        clock,
        flow.safety.min_click_interval_ms / 1000,
        (
            flow.safety.click_jitter_ms[0] / 1000,
            flow.safety.click_jitter_ms[1] / 1000,
        ),
    )
    runner = compile_flow(
        flow,
        template_root,
        GatedInput(
            StopAwareInput(
                controller
                if controller is not None
                else AdbInput(adb, cast(AdbFrameSource, source), zoom_out=zoom_out),
                control.stop_event,
            ),
            gate,
        ),
        clock,
        text_value=text_value,
    )
    return runner
