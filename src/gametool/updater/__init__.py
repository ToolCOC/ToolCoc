"""Signed updates for the desktop application and game assets."""

from .assets import AssetsInstaller
from .manifest import (
    AppRelease,
    AssetsRelease,
    Manifest,
    ManifestError,
    parse_manifest,
    verify_file,
)
from .state import JsonStateStore

__all__ = [
    "AppRelease",
    "AssetsInstaller",
    "AssetsRelease",
    "JsonStateStore",
    "Manifest",
    "ManifestError",
    "parse_manifest",
    "verify_file",
]
