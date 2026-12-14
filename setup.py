"""Map the source tree to the published gametool package."""

import json
from pathlib import Path

from setuptools import find_packages, setup

setup(
    version=json.loads(Path("package.json").read_text(encoding="utf-8"))["version"],
    package_data={"gametool": ["py.typed"]},
    package_dir={"gametool": "src"},
    packages=["gametool", *(f"gametool.{name}" for name in find_packages("src"))],
)
