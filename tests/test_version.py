import json
from importlib.metadata import version
from pathlib import Path

from gametool import __version__


def test_python_package_uses_package_json_version() -> None:
    root = Path(__file__).resolve().parents[1]
    expected = json.loads((root / "package.json").read_text(encoding="utf-8"))["version"]

    assert __version__ == expected
    assert version("gametool") == expected
