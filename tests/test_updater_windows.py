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


def test_exe_installer_stages_update_on_install_drive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = tmp_path / "install-drive"
    download = tmp_path / "download-drive"
    install.mkdir()
    download.mkdir()
    current = install / "GameTool.exe"
    new = download / "GameTool.exe"
    current.write_bytes(b"old")
    new.write_bytes(b"new")
    launched: list[Path] = []
    original_replace = Path.replace

    def replace(source: Path, target: Path) -> Path:
        assert source.parent == target.parent
        return original_replace(source, target)

    monkeypatch.setattr(Path, "replace", replace)
    WindowsExeInstaller(current, launched.append).apply(new)

    assert current.read_bytes() == b"new"
    assert current.with_suffix(".old").read_bytes() == b"old"
    assert new.read_bytes() == b"new"
    assert launched == [current]
    assert not current.with_suffix(".update").exists()


def test_exe_installer_keeps_current_when_staging_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    current = tmp_path / "GameTool.exe"
    new = tmp_path / "new.exe"
    current.write_bytes(b"old")
    new.write_bytes(b"new")

    def broken(_source: Path, target: Path) -> None:
        target.write_bytes(b"partial")
        raise OSError("copy failed")

    monkeypatch.setattr("gametool.updater.windows_exe.shutil.copyfile", broken)
    with pytest.raises(OSError, match="copy failed"):
        WindowsExeInstaller(current, lambda _path: None).apply(new)
    assert current.read_bytes() == b"old"
    assert not current.with_suffix(".old").exists()
    assert not current.with_suffix(".update").exists()
