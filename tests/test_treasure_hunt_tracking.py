import tkinter as tk
from pathlib import Path
from queue import Empty, Queue
from time import monotonic, sleep
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from gametool.core import Frame
from gametool.features.treasure_hunt.solver import solve
from gametool.features.treasure_hunt.vision import BoardTracker, read_board, stage_reader
from gametool.ui.tabs import treasure_hunt


def board_frame(size, opened=None):
    hsv = np.zeros((800, 500, 3), dtype=np.uint8)
    hsv[200:555, 70:413] = (170, 82, 103)
    for row in range(size):
        for col in range(size):
            if opened and (row, col) in opened:
                if opened[row, col] == "hit":
                    x = round(241.5 + (col - (size - 1) / 2) * 44.25)
                    y = round(377.5 + (row - (size - 1) / 2) * 45.1)
                    hsv[y - 7 : y + 7, x - 10 : x + 10] = (2, 225, 229)
                continue
            x = round(241.5 + (col - (size - 1) / 2) * 44.25)
            y = round(377.5 + (row - (size - 1) / 2) * 45.1)
            hsv[y - 21 : y + 21, x - 21 : x + 21] = (110, 120, 220)
    return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)


@pytest.mark.parametrize("size", (5, 6, 7))
def test_reads_board_and_rejects_other_grid_sizes(size):
    frame = board_frame(size, {(1, 1): "empty", (2, 2): "hit"})
    expected = ["unknown"] * size**2
    expected[size + 1] = "empty"
    expected[size * 2 + 2] = "hit"
    for candidate in (5, 6, 7):
        observed = BoardTracker(candidate).read(frame)
        assert observed == (tuple(expected) if candidate == size else None)


def test_transient_observation_does_not_replace_confirmed_board():
    tracker = BoardTracker(5)
    covered = ("unknown",) * 25
    changed = ("hit", *covered[1:])
    assert not tracker.observe(covered, 0)
    assert tracker.tick(0.3)
    assert not tracker.observe(changed, 1.0)
    assert not tracker.observe(covered, 1.1)
    assert not tracker.tick(1.5)
    assert tracker.published == covered
    assert not tracker.observe(None, 2)
    assert not tracker.tick(2.3)
    assert tracker.tick(2.7)
    assert tracker.published is None


def recorded_frame(number):
    path = Path(__file__).parent / "fixtures" / "treasure_hunt" / f"photo_{number}.jpg"
    return cv2.imread(str(path))


@pytest.mark.parametrize(
    ("number", "stage", "remaining", "hits", "layouts"),
    [
        (2, 2, ((2, 2, 1), (1, 2, 2)), (), 2514),
        (4, 2, ((2, 2, 1), (1, 2, 2)), (24,), 226),
        (5, 2, ((1, 2, 1),), (), 10),
        (7, 3, ((1, 2, 1),), (), 13),
    ],
)
def test_recorded_stage_inventory_and_probabilities(number, stage, remaining, hits, layouts):
    image = recorded_frame(number)
    size = (540, round(image.shape[0] * 540 / image.shape[1]))
    frame = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    observed = read_board(frame, 5, stage_reader(Path(__file__).parents[1] / "assets"))
    assert observed is not None
    assert (observed.stage, observed.item_set, observed.remaining) == (stage, 0, remaining)
    assert tuple(i for i, _ in observed.patches) == hits
    assert tuple(i for i, state in enumerate(observed.cells) if state == "hit") == hits
    result = solve(5, remaining, observed.cells)
    assert result.total == layouts
    unopened = [
        chance for cell, chance in zip(observed.cells, result.probabilities) if cell == "unknown"
    ]
    assert any(0 < chance < 1 for chance in unopened)
    assert 1.0 not in unopened


def test_start_tracks_frames_and_refreshes_grid(monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")

    frames = Queue()

    class Source:
        stopped = False

        def start(self):
            pass

        def latest(self):
            try:
                return Frame(frames.get(timeout=0.03), monotonic(), 1)
            except Empty:
                return None

        def stop(self):
            self.stopped = True

    source = Source()
    monkeypatch.setattr(treasure_hunt, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(treasure_hunt, "open_source", lambda: source)
    try:
        tab = tk.ttk.Frame(root)
        tab.pack()
        treasure_hunt.build(tab)
        board = next(widget for widget in tab.winfo_children() if isinstance(widget, tk.Canvas))
        controls = tab.winfo_children()[0]
        toggle = next(
            widget for widget in controls.winfo_children() if isinstance(widget, tk.ttk.Button)
        )
        stage_picker = next(
            widget for widget in controls.winfo_children() if isinstance(widget, tk.ttk.Combobox)
        )

        def wait_until(condition):
            deadline = monotonic() + 3
            while monotonic() < deadline:
                root.update()
                if condition():
                    return
                sleep(0.01)
            assert condition()

        def texts():
            return [
                board.itemcget(item, "text")
                for item in board.find_withtag("all")
                if board.type(item) == "text"
            ]

        initial_frame = board.find_all()[0]
        toggle.invoke()
        frames.put(recorded_frame(2))
        wait_until(lambda: stage_picker.get() == "2" and bool(board.find_withtag("recommended")))
        frames.put(recorded_frame(4))
        wait_until(
            lambda: any(board.type(item) == "image" for item in board.find_withtag("cell-24"))
        )
        assert board.find_all()[0] == initial_frame
        frames.put(recorded_frame(5))
        wait_until(
            lambda: (
                "%" in "".join(texts())
                and all(board.type(item) != "image" for item in board.find_withtag("cell-24"))
            )
        )
        frames.put(recorded_frame(7))
        wait_until(lambda: stage_picker.get() == "3" and bool(board.find_withtag("recommended")))
        assert "100%" not in texts()
        toggle.invoke()
        wait_until(lambda: source.stopped)
        assert "%" not in "".join(texts())
    finally:
        root.destroy()
