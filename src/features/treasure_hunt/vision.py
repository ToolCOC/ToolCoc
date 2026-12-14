from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class BoardTracker:
    size: int
    published: tuple[str, ...] | None = None
    pending: tuple[str, ...] | None = None
    pending_since: float = 0.0

    def observe(
        self,
        cells: tuple[str, ...] | None,
        now: float,
    ) -> bool:
        if cells != self.pending:
            self.pending = cells
            self.pending_since = now
            return False
        return self.tick(now)

    def tick(self, now: float) -> bool:
        if self.pending == self.published or now - self.pending_since < 0.25:
            return False
        self.published = self.pending
        return True

    def read(self, image: np.ndarray) -> tuple[str, ...] | None:
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        soil = cv2.inRange(hsv, (150, 35, 55), (179, 145, 150))
        cover = cv2.inRange(hsv, (80, 45, 110), (135, 255, 255))
        _, _, components, _ = cv2.connectedComponentsWithStats(soil)
        for left, top, width, height, area in sorted(components[1:], key=lambda row: -row[4]):
            if width < image.shape[1] * 0.35 or not 0.92 <= width / height <= 1.08:
                continue
            if area < 0.13 * width * height:
                continue
            # The game centers all three grid sizes in the same square tray.
            step_x, step_y = width * 0.129, height * 0.127
            center_x, center_y = left + width / 2, top + height / 2
            left_x = center_x - (self.size - 1) / 2 * step_x
            top_y = center_y - (self.size - 1) / 2 * step_y
            cells = []
            for row in range(self.size):
                for col in range(self.size):
                    x, y = left_x + col * step_x, top_y + row * step_y
                    inner = np.s_[
                        round(y - step_y * 0.29) : round(y + step_y * 0.29),
                        round(x - step_x * 0.29) : round(x + step_x * 0.29),
                    ]
                    blue = np.count_nonzero(cover[inner]) / cover[inner].size
                    brown = np.count_nonzero(soil[inner]) / soil[inner].size
                    if blue >= 0.60:
                        cells.append("unknown")
                    elif brown >= 0.94:
                        cells.append("empty")
                    elif brown >= 0.20 and blue < 0.25:
                        cells.append("hit")
                    else:
                        break
                else:
                    continue
                break

            if len(cells) != self.size**2 or "unknown" not in cells:
                continue
            if not any(
                cell == "unknown"
                for index, cell in enumerate(cells)
                if 0 in divmod(index, self.size) or self.size - 1 in divmod(index, self.size)
            ):
                continue
            # Covered tiles outside the expected grid indicate a different grid size.
            y1, y2 = round(top_y - step_y * 0.56), round(top_y + step_y * (self.size - 0.44))
            x1, x2 = round(left_x - step_x * 0.56), round(left_x + step_x * (self.size - 0.44))
            tray_cover = np.count_nonzero(cover[top : top + height, left : left + width])
            grid_cover = np.count_nonzero(cover[y1:y2, x1:x2])
            if tray_cover - grid_cover < step_x * step_y:
                return tuple(cells)
        return None
