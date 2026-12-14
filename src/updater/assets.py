from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path

from gametool.config import load_flow

from .manifest import ManifestError


class AssetsInstaller:
    def __init__(self, root: Path):
        self.root = root

    def current_version(self) -> int:
        try:
            return int(json.loads((self.root / "current.json").read_text())["version"])
        except (OSError, ValueError, KeyError, TypeError):
            return 0

    def current_paths(self) -> tuple[Path, Path] | None:
        version = self.current_version()
        bundle = self.root / f"v{version}"
        if version and bundle.is_dir():
            return bundle / "flow.yaml", bundle / "templates"
        return None

    def apply(self, archive: Path, version: int) -> None:
        if version <= self.current_version():
            raise ManifestError("Assets version must increase")
        staging = self.root / f"v{version}.tmp"
        target = self.root / f"v{version}"
        self.root.mkdir(parents=True, exist_ok=True)
        shutil.rmtree(staging, ignore_errors=True)
        if target.exists():
            shutil.rmtree(target)
        staging.mkdir()
        try:
            with zipfile.ZipFile(archive) as bundle:
                if (
                    len(bundle.infolist()) > 2000
                    or sum(item.file_size for item in bundle.infolist()) > 200 * 1024 * 1024
                ):
                    raise ManifestError("Assets archive too large")
                for item in bundle.infolist():
                    destination = (staging / item.filename).resolve()
                    if (
                        not destination.is_relative_to(staging.resolve())
                        or item.is_dir()
                        and item.filename.startswith("/")
                    ):
                        raise ManifestError("Unsafe assets path")
                    if (
                        item.filename.startswith("/")
                        or "\\" in item.filename
                        or (item.external_attr >> 16) & 0o170000 == 0o120000
                    ):
                        raise ManifestError("Unsafe assets entry")
                    bundle.extract(item, staging)
            load_flow(staging / "flow.yaml", staging / "templates")
            staging.rename(target)
            pointer = self.root / "current.tmp"
            pointer.write_text(json.dumps({"version": version}), encoding="utf-8")
            pointer.replace(self.root / "current.json")
            versions = sorted(
                (
                    path
                    for path in self.root.glob("v[0-9]*")
                    if path.is_dir() and path.name[1:].isdigit()
                ),
                key=lambda path: int(path.name[1:]),
                reverse=True,
            )
            for old in versions[2:]:
                shutil.rmtree(old)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def rollback(self, previous: int) -> None:
        if previous and (self.root / f"v{previous}").is_dir():
            pointer = self.root / "current.tmp"
            pointer.write_text(json.dumps({"version": previous}), encoding="utf-8")
            pointer.replace(self.root / "current.json")
        elif previous == 0:
            (self.root / "current.json").unlink(missing_ok=True)

    def rollback_previous(self) -> int:
        current = self.current_version()
        older = sorted(
            (
                int(path.name[1:])
                for path in self.root.glob("v[0-9]*")
                if path.is_dir() and path.name[1:].isdigit() and int(path.name[1:]) < current
            ),
            reverse=True,
        )
        previous = older[0] if older else 0
        self.rollback(previous)
        return previous
