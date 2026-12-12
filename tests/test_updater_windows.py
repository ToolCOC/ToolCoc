from pathlib import Path

import pytest

from gametool.updater.windows_installer import WindowsInstaller


def test_installer_launches_verified_setup_silently(tmp_path: Path) -> None:
    setup = tmp_path / "GameToolUpdate.exe"
    setup.write_bytes(b"installer")
    launched: list[list[str]] = []

    WindowsInstaller(launched.append).apply(setup)

    assert launched == [[
        str(setup),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CLOSEAPPLICATIONS",
        "/NORESTARTAPPLICATIONS",
        "/UPDATE=1",
    ]]


def test_failed_installer_launch_raises_without_removing_download(tmp_path: Path) -> None:
    setup = tmp_path / "GameToolUpdate.exe"
    setup.write_bytes(b"installer")

    def fail(_args: list[str]) -> None:
        raise OSError("cannot start installer")

    with pytest.raises(OSError, match="cannot start installer"):
        WindowsInstaller(fail).apply(setup)
    assert setup.read_bytes() == b"installer"
