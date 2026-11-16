from pathlib import Path

import pytest

from gametool.updater.windows_exe import WindowsExeInstaller


def test_exe_installer_restores_old_file_on_launch_failure(tmp_path: Path) -> None:
    current = tmp_path / "GameTool.exe"
    new = tmp_path / "new.exe"
    current.write_bytes(b"old")
    new.write_bytes(b"new")

    def broken(_: Path) -> None:
        raise OSError("launch failed")

    with pytest.raises(OSError):
        WindowsExeInstaller(current, broken).apply(new)
    assert current.read_bytes() == b"old"
