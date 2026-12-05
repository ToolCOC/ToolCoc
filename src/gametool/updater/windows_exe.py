from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from .state import JsonStateStore


def launch_exe(path: Path) -> None:
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    subprocess.Popen(
        [str(path), "--post-update"],
        env=env,
        close_fds=True,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


class WindowsExeInstaller:
    def __init__(self, current: Path | None = None, launch: Callable[[Path], None] = launch_exe):
        self.current = current or Path(sys.executable)
        self.launch = launch

    def apply(self, new_exe: Path, state: JsonStateStore | None = None, version: str = "") -> None:
        if sys.platform != "win32" and self.current == Path(sys.executable):
            raise RuntimeError("Executable update requires Windows")
        if not os.access(self.current.parent, os.W_OK):
            raise PermissionError("Move GameTool to a writable user folder")
        old = self.current.with_suffix(".old")
        staged = self.current.with_suffix(".update")
        staged.unlink(missing_ok=True)
        try:
            shutil.copyfile(new_exe, staged)
            old.unlink(missing_ok=True)
            self.current.rename(old)
            try:
                staged.replace(self.current)
                if state is not None:
                    state.update(pending_verify={"version": version, "attempts": 0})
                self.launch(self.current)
            except Exception:
                self.current.unlink(missing_ok=True)
                old.rename(self.current)
                if state is not None:
                    state.update(pending_verify=None)
                raise
        finally:
            staged.unlink(missing_ok=True)


def post_update_guard(state: JsonStateStore, current: Path | None = None) -> None:
    current = current or Path(sys.executable)
    pending = state.read().get("pending_verify")
    if not isinstance(pending, dict):
        return
    attempts = int(pending.get("attempts", 0)) + 1
    if attempts <= 2:
        state.update(pending_verify={**pending, "attempts": attempts})
        return
    old = current.with_suffix(".old")
    if not old.exists():
        return
    failed = state.read().get("failed_versions", [])
    state.update(pending_verify=None, failed_versions=[*failed, pending.get("version")])
    current.rename(current.with_suffix(".failed"))
    old.rename(current)
    launch_exe(current)
    os._exit(0)


def confirm_update(state: JsonStateStore, current: Path | None = None) -> None:
    if state.read().get("pending_verify"):
        state.update(pending_verify=None)
        (current or Path(sys.executable)).with_suffix(".old").unlink(missing_ok=True)
