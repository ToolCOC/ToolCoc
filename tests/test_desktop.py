from pathlib import Path
from threading import Event

import numpy as np
import pytest

from gametool.core import Frame, Point
from gametool.desktop import (
    DesktopControl,
    LdInstance,
    LdWindow,
    StopAwareInput,
    StopRequested,
    check_resolution,
    clear_output,
    is_ldplayer_process,
    load_timeout,
    parse_adb_devices,
    parse_ldconsole_list2,
    run_session,
    save_timeout,
    select_ldplayer_serial,
)


def test_ldplayer_serial_uses_matching_instance_when_other_emulator_is_connected():
    windows = [LdWindow(111, "LDPlayer", 1234, Path("C:/LDPlayer/dnplayer.exe"))]
    instances = [LdInstance(0, "LDPlayer", 111, 1234)]
    devices = parse_adb_devices(
        "List of devices attached\nemulator-5554\tdevice\nemulator-5556\tdevice\n"
    )

    assert select_ldplayer_serial(windows, devices, instances) == "emulator-5554"


def test_ldplayer_serial_prefers_registered_device_when_tcp_alias_is_also_connected():
    windows = [LdWindow(111, "LDPlayer", 1234, Path("C:/LDPlayer/dnplayer.exe"))]
    instances = [LdInstance(0, "LDPlayer", 111, 1234)]

    assert (
        select_ldplayer_serial(windows, ["127.0.0.1:5555", "emulator-5554"], instances)
        == "emulator-5554"
    )


def test_ldplayer_serial_refuses_unmapped_window():
    windows = [LdWindow(111, "LDPlayer", 1234, Path("C:/LDPlayer/dnplayer.exe"))]
    devices = ["emulator-5554", "emulator-5556"]

    with pytest.raises(ValueError, match="ldconsole list2"):
        select_ldplayer_serial(windows, devices, [])


def test_ldplayer_serial_requires_running_window():
    with pytest.raises(ValueError, match="LDPlayer window"):
        select_ldplayer_serial([], ["emulator-5554"], [])


def test_browser_title_does_not_count_as_ldplayer_process():
    assert is_ldplayer_process(Path("C:/Google/Chrome/chrome.exe")) is False
    assert is_ldplayer_process(Path("C:/LDPlayer/dnplayer.exe")) is True


def test_ldconsole_parser_keeps_running_instances():
    output = "0,LDPlayer,111,222,1,1234,4444,1080,1920,480\n1,LDPlayer-1,333,444,0,2345,5555\n"

    assert parse_ldconsole_list2(output) == [LdInstance(0, "LDPlayer", 111, 1234)]


def test_resolution_guard_checks_actual_framebuffer():
    check_resolution(1080, 1920)
    with pytest.raises(ValueError, match="1080x1920"):
        check_resolution(1080, 2400)


def test_apply_timeout_changes_running_runner():
    class Runner:
        change_timeout_s = 5.0

    runner = Runner()
    control = DesktopControl(5000)
    control.attach(runner)

    control.apply_timeout_ms("2500")

    assert control.timeout_ms == 2500
    assert runner.change_timeout_s == 2.5
    with pytest.raises(ValueError, match="timeout"):
        control.apply_timeout_ms("0")


def test_wrong_resolution_stops_before_runner_is_created(tmp_path: Path):
    class Source:
        raw_width = 1080
        raw_height = 2400
        stopped = False

        def start(self):
            pass

        def latest(self):
            return Frame(np.zeros((1200, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            self.stopped = True

    source = Source()
    created = []

    with pytest.raises(ValueError, match="1080x1920"):
        run_session(
            source,
            lambda: created.append(True),
            DesktopControl(5000),
            lambda event: None,
            tmp_path,
            480,
        )

    assert created == []
    assert source.stopped is True


def test_wrong_density_stops_before_runner_is_created(tmp_path: Path):
    class Source:
        raw_width = 1080
        raw_height = 1920
        stopped = False

        def start(self):
            pass

        def latest(self):
            return Frame(np.zeros((960, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            self.stopped = True

    source = Source()
    created = []

    with pytest.raises(ValueError, match="480 DPI"):
        run_session(
            source,
            lambda: created.append(True),
            DesktopControl(5000),
            lambda event: None,
            tmp_path,
            320,
        )

    assert created == []
    assert source.stopped is True


def test_stop_after_capture_sends_no_click(tmp_path: Path):
    stop = Event()

    class Source:
        raw_width = 1080
        raw_height = 1920
        stopped = False

        def start(self):
            pass

        def latest(self):
            stop.set()
            return Frame(np.zeros((960, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            self.stopped = True

    source = Source()
    created = []
    control = DesktopControl(5000, stop_event=stop)

    result = run_session(
        source, lambda: created.append(True), control, lambda event: None, tmp_path, 480
    )

    assert result == "stopped"
    assert created == []
    assert source.stopped is True


def test_stop_during_matching_blocks_new_input():
    stopped = Event()
    taps: list[Point] = []

    class Input:
        def tap(self, point: Point):
            taps.append(point)

        def swipe(self, start: Point, end: Point, duration_ms: int):
            raise AssertionError("unexpected swipe")

    guarded = StopAwareInput(Input(), stopped)
    stopped.set()

    with pytest.raises(StopRequested):
        guarded.tap(Point(270, 500))

    assert taps == []


def test_stop_during_process_reports_stopped_instead_of_error(tmp_path: Path):
    stopped = Event()

    class Source:
        raw_width = 1080
        raw_height = 1920

        def start(self):
            pass

        def latest(self):
            return Frame(np.zeros((960, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            pass

    class Input:
        def tap(self, point: Point):
            raise AssertionError("tap after stop")

        def swipe(self, start: Point, end: Point, duration_ms: int):
            raise AssertionError("swipe after stop")

    class Runner:
        change_timeout_s = 5.0

        def process(self, frame):
            stopped.set()
            StopAwareInput(Input(), stopped).tap(Point(270, 500))

    events = []
    result = run_session(
        Source(), lambda: Runner(), DesktopControl(5000, stopped), events.append, tmp_path, 480
    )

    assert result == "stopped"
    assert events[-1]["event"] == "stopped"


def test_finished_session_emits_log_and_stops_source(tmp_path: Path):
    class Source:
        raw_width = 1080
        raw_height = 1920
        stopped = False

        def start(self):
            pass

        def latest(self):
            return Frame(np.zeros((960, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            self.stopped = True

    class Runner:
        def __init__(self):
            self.change_timeout_s = 5.0
            self.events = []
            self.paused_reason = None
            self.finished = False

        def process(self, frame):
            self.events.append({"event": "click", "screen": "accept"})
            self.finished = True

    source = Source()
    runner = Runner()
    emitted = []

    result = run_session(
        source, lambda: runner, DesktopControl(2500), emitted.append, tmp_path, 480
    )

    assert result == "finished"
    assert runner.change_timeout_s == 2.5
    assert source.stopped is True
    assert [event["event"] for event in emitted] == ["ready", "click", "session_end"]
    assert emitted[0]["density"] == 480
    assert '"screen": "accept"' in (tmp_path / "events.jsonl").read_text(encoding="utf-8")


def test_clear_output_removes_logs_and_captures_but_keeps_settings(tmp_path: Path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "events.jsonl").write_text("event", encoding="utf-8")
    (output / "paused_20261114_120000.png").write_bytes(b"image")
    (tmp_path / "settings.json").write_text("settings", encoding="utf-8")

    clear_output(output)
    clear_output(output)

    assert not output.exists()
    assert (tmp_path / "settings.json").read_text(encoding="utf-8") == "settings"


def test_timeout_setting_is_saved_and_loaded(tmp_path: Path):
    settings = tmp_path / "GameTool" / "settings.json"

    save_timeout(settings, 2750)

    assert load_timeout(settings) == 2750
    settings.write_text("broken", encoding="utf-8")
    assert load_timeout(settings) == 5000
