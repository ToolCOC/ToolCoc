from pathlib import Path
from queue import Queue
from threading import Event

from gametool.desktop import DesktopControl, DesktopSettings, load_settings
from gametool.gui import GameToolWindow


def test_clear_logs_button_clears_visible_rows_and_saved_capture(tmp_path: Path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    (output / "events.jsonl").write_text("event", encoding="utf-8")
    (output / "paused.png").write_bytes(b"image")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    class Log:
        def __init__(self):
            self.rows = ["old"]

        def get_children(self):
            return self.rows[:]

        def delete(self, row):
            self.rows.remove(row)

    class Status:
        value = ""

        def set(self, value):
            self.value = value

    window = GameToolWindow.__new__(GameToolWindow)
    window.worker = None
    window.log = Log()
    window.status_var = Status()

    window.clear_logs()

    assert window.log.rows == []
    assert not output.exists()
    assert window.status_var.value == "Đã xóa log và ảnh chụp"


def test_clear_logs_waits_for_running_session_to_close_files(tmp_path: Path, monkeypatch):
    output = tmp_path / "output"
    output.mkdir()
    (output / "events.jsonl").write_text("event", encoding="utf-8")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    class Worker:
        def is_alive(self):
            return True

    class Button:
        def configure(self, **kwargs):
            pass

    class Status:
        value = ""

        def set(self, value):
            self.value = value

    class Log:
        def get_children(self):
            return ["old"]

        def delete(self, row):
            pass

    class Root:
        def after(self, delay, callback):
            pass

    window = GameToolWindow.__new__(GameToolWindow)
    window.worker = Worker()
    window.control = type("Control", (), {"stop_event": Event()})()
    window.start_button = Button()
    window.stop_button = Button()
    window.status_var = Status()
    window.log = Log()
    window.root = Root()
    window.messages = Queue()
    window._clear_after_stop = False
    window.append_log = lambda event, details: None

    window.clear_logs()

    assert window.control.stop_event.is_set()
    assert output.exists()

    window.messages.put({"event": "worker_done"})
    window.poll()

    assert not output.exists()
    assert window.status_var.value == "Đã xóa log và ảnh chụp"


def test_apply_saves_session_interval_and_run_mode(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    class Value:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    window = GameToolWindow.__new__(GameToolWindow)
    window.control = DesktopControl()
    window.timeout_var = Value("2500")
    window.interval_var = Value("7500")
    window.run_count_var = Value("3")
    window.forever_var = Value(True)
    window.retreat_var = Value("Khô máu")
    window.append_log = lambda event, details: None

    assert window.apply() is True
    assert window.control.settings() == DesktopSettings(2500, 7500, 3, True, "never")
    assert load_settings(tmp_path / "settings.json") == DesktopSettings(
        2500, 7500, 3, True, "never"
    )


def test_retry_events_show_delay_and_exhaustion_in_gui():
    class Status:
        value = ""

        def set(self, value):
            self.value = value

    class Root:
        def after(self, delay, callback):
            pass

    window = GameToolWindow.__new__(GameToolWindow)
    window.status_var = Status()
    window.root = Root()
    window.messages = Queue()
    logs = []
    window.append_log = lambda event, details: logs.append((event, details))

    window.messages.put(
        {"event": "retry", "reason": "session paused", "attempt": 2, "max": 5, "delay_ms": 5000}
    )
    window.poll()
    assert "2/5" in window.status_var.value
    assert "5000 ms" in window.status_var.value

    window.messages.put({"event": "retry_exhausted", "reason": "session paused", "attempts": 5})
    window.poll()
    assert "5" in window.status_var.value
    assert logs[-1][0] == "Hết lượt thử"
