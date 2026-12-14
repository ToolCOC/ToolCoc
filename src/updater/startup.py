"""Verify the signed release policy before starting any GameTool module."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from gametool import __version__
from gametool.desktop.session import data_root

from .http import fetch_manifest
from .service import UpdateService
from .state import JsonStateStore
from .trusted_keys import PUBLIC_KEYS
from .windows_installer import WindowsInstaller


class UpdateGateError(RuntimeError):
    pass


def check_startup(
    fetch: Callable[[], bytes],
    keys: list[bytes],
    state: JsonStateStore,
    version: str,
    update_root: Path,
    install: Callable[[Path], None],
) -> bool:
    events: list[dict[str, Any]] = []
    service = UpdateService(fetch, keys, state, version, events.append)
    service.check()
    for event in events:
        if event["event"] == "update_mandatory":
            install(service.download_release("app", update_root))
            return False
        if event["event"] == "update_blocked":
            raise UpdateGateError(event["message"] or "GameTool tạm dừng.")
        if event["event"] == "update_error":
            raise UpdateGateError(event["message"])
        if event["event"] == "update_allowed":
            return True
    raise UpdateGateError("Không thể xác minh phiên bản GameTool.")


def run_startup_gate() -> bool:
    return check_startup(
        lambda: fetch_manifest("https://toolcoc.firebaseapp.com/version.json"),
        PUBLIC_KEYS,
        JsonStateStore(data_root() / "state.json"),
        __version__,
        data_root(),
        WindowsInstaller().apply,
    )
