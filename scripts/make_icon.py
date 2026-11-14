from pathlib import Path

from gametool.icon import build_icon


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    build_icon(root / "assets" / "logo.jpg", root / "assets" / "logo.ico")
