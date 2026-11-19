"""Verify Firebase manifest and both R2 release objects before rollout."""

from __future__ import annotations

import sys
from pathlib import Path

from gametool import __version__
from gametool.updater.http import download, fetch_manifest
from gametool.updater.manifest import parse_manifest, verify_file
from gametool.updater.trusted_keys import PUBLIC_KEYS


def main() -> None:
    import tempfile
    import threading

    raw = fetch_manifest("https://toolcoc.firebaseapp.com/version.json")
    manifest = parse_manifest(raw, PUBLIC_KEYS, 0, __version__)
    with tempfile.TemporaryDirectory() as directory:
        for release in (manifest.app, manifest.assets):
            path = Path(directory) / "download"
            download(release.url, path, release.size, lambda _done, _total: None, threading.Event())
            verify_file(path, release.sha256, release.size)
    print(f"Manifest sequence {manifest.sequence} and both R2 objects verified")


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    main()
