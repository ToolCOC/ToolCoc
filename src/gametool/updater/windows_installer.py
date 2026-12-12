from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path


def launch_installer(args: list[str]) -> None:
    subprocess.Popen(
        args,
        close_fds=True,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


class WindowsInstaller:
    def __init__(self, launch: Callable[[list[str]], None] = launch_installer):
        self.launch = launch

    def apply(self, setup: Path) -> None:
        if not setup.is_file():
            raise FileNotFoundError(setup)
        self.launch([
            str(setup),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/CLOSEAPPLICATIONS",
            "/NORESTARTAPPLICATIONS",
            "/UPDATE=1",
        ])
