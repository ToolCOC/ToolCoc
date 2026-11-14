import struct
from pathlib import Path

import cv2
import numpy as np

from gametool.icon import build_icon


def test_logo_converts_to_multisize_windows_icon(tmp_path: Path):
    output = tmp_path / "logo.ico"

    build_icon(Path("assets/logo.jpg"), output)

    data = output.read_bytes()
    assert struct.unpack_from("<HHH", data) == (0, 1, 5)
    sizes = []
    for index in range(5):
        width, height, _, _, _, _, length, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + index * 16
        )
        size = width or 256
        sizes.append(size)
        assert (height or 256) == size
        decoded = cv2.imdecode(
            np.frombuffer(data[offset : offset + length], np.uint8), cv2.IMREAD_COLOR
        )
        assert decoded is not None
        assert decoded.shape[:2] == (size, size)
    assert sizes == [16, 32, 48, 64, 256]
