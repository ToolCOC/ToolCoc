import struct
from pathlib import Path

import cv2


def build_icon(source: Path, output: Path) -> None:
    image = cv2.imread(str(source), cv2.IMREAD_COLOR)
    if image is None:
        raise FileNotFoundError(source)
    if image.shape[0] != image.shape[1]:
        raise ValueError("App logo must be square")

    payloads: list[tuple[int, bytes]] = []
    for size in (16, 32, 48, 64, 256):
        resized = cv2.resize(image, (size, size), interpolation=cv2.INTER_AREA)
        encoded, png_image = cv2.imencode(".png", resized)
        if not encoded:
            raise ValueError(f"Could not encode {size}x{size} app icon")
        payloads.append((size, png_image.tobytes()))

    icon = bytearray(struct.pack("<HHH", 0, 1, len(payloads)))
    offset = 6 + 16 * len(payloads)
    for size, payload in payloads:
        dimension = size if size < 256 else 0
        icon.extend(
            struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(payload), offset)
        )
        offset += len(payload)
    for _, payload in payloads:
        icon.extend(payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(icon)
