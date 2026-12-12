import gc
import json
import tkinter as tk
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from queue import Queue
from threading import Event
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from gametool.campaign_selection import CampaignFormationSelection
from gametool.core import Frame, Point
from gametool.cozy_farm import load_last_utc_slot
from gametool.desktop import DesktopControl, DesktopSettings, load_settings
from gametool.gui import GameToolWindow


def test_main_does_not_create_game_window_before_forced_update(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gametool.gui import main

    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.run_startup_gate", lambda: False, raising=False)
    monkeypatch.setattr("gametool.gui.tk.Tk", lambda: pytest.fail("Main GUI must stay closed"))

    main()


def test_main_stays_closed_when_startup_check_fails_and_user_cancels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from gametool.gui import main

    def fail_check() -> bool:
        raise OSError("offline")

    prompts: list[str] = []
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.run_startup_gate", fail_check)
    monkeypatch.setattr("gametool.gui.tk.Tk", lambda: pytest.fail("Main GUI must stay closed"))
    monkeypatch.setattr(
        "gametool.gui.messagebox.askretrycancel",
        lambda _title, message: prompts.append(message) or False,
    )

    main()

    assert prompts and "offline" in prompts[0]


def test_campaign_home_log_identifies_formation_screen():
    window = object.__new__(GameToolWindow)
    window.messages = Queue()
    window.messages.put({"event": "campaign_home", "score": 0.843})
    status = SimpleNamespace(set=lambda value: setattr(status, "value", value))
    window.campaign_status_var = status
    logs = []
    window.append_log = lambda title, detail, module=None: logs.append((title, detail, module))
    window._apply_update = lambda: None
    window._tick_cozy_schedule = lambda: None
    window.root = SimpleNamespace(after=lambda *args: None)

    window.poll()

    assert status.value == "Đã nhận diện màn xếp đội hình Chiến dịch"
    assert logs == [("Màn xếp đội hình", "Đã nhận diện · độ tin cậy 0.843", "campaign")]


@pytest.mark.parametrize(
    ("size", "density", "expected"),
    [
        ((1080, 2400), 480, "actual framebuffer is 1080x2400"),
        ((1080, 1920), 320, "actual Android density is 320 DPI"),
    ],
)
def test_gui_preflight_blocks_invalid_ldplayer_without_engine_or_tracking(
    monkeypatch, size, density, expected
):
    class Thread:
        def __init__(self, *, target, **_kwargs):
            self.target = target

        def start(self):
            self.target()

    class Adb:
        def __init__(self, _path, _serial):
            pass

        def framebuffer_size(self):
            return size

        def display_density(self):
            return density

    monkeypatch.setattr("gametool.gui.discover_ldplayer", lambda: (Path("adb"), "one", "LDPlayer"))
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.threading.Thread", Thread)
    monkeypatch.setattr("gametool.gui.write_log_event", lambda *args: pytest.fail("tracked"))
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    ran = []

    window._start_checked_worker(lambda: ran.append(True), "worker", Event())

    assert ran == []
    events = list(window.messages.queue)
    assert [event["event"] for event in events] == ["preflight_error", "worker_done"]
    assert expected in events[0]["reason"]


def test_gui_preflight_starts_engine_only_after_valid_display_and_respects_stop(monkeypatch):
    class Thread:
        def __init__(self, *, target, **_kwargs):
            self.target = target

        def start(self):
            self.target()

    class Adb:
        def __init__(self, _path, _serial):
            pass

        def framebuffer_size(self):
            return 1080, 1920

        def display_density(self):
            return 480

    monkeypatch.setattr("gametool.gui.discover_ldplayer", lambda: (Path("adb"), "one", "LDPlayer"))
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.threading.Thread", Thread)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    ran = []

    window._start_checked_worker(lambda: ran.append(True), "worker", Event())
    assert ran == [True]
    assert window.messages.empty()

    stopped = Event()
    stopped.set()
    window._start_checked_worker(lambda: ran.append(True), "worker", stopped)
    assert ran == [True]
    assert [event["event"] for event in window.messages.queue] == ["stopped", "worker_done"]


def test_campaign_source_link_opens_formation_url_and_clears_when_missing(monkeypatch):
    import webbrowser

    window = object.__new__(GameToolWindow)
    window.messages = Queue()
    source = SimpleNamespace(set=lambda value: setattr(source, "value", value))
    window.campaign_source_var = source
    window.campaign_status_var = SimpleNamespace(set=lambda value: None)
    window.campaign_stage_var = SimpleNamespace(set=lambda value: None)
    window._render_campaign_board = lambda: None
    window.append_log = lambda *args, **kwargs: None
    window._apply_update = lambda: None
    window._tick_cozy_schedule = lambda: None
    window.root = SimpleNamespace(after=lambda *args: None)
    opened = []
    monkeypatch.setattr(webbrowser, "open_new_tab", opened.append)
    url = "https://critterformations.com/chapter/41/#stage-41-11"

    window.messages.put({
        "event": "campaign_formation", "chapter": 41, "stage": 14,
        "level": "Lv.845", "source_url": url, "errors": [],
    })
    window.poll()
    window._open_campaign_source()

    assert source.value == f"Nguồn: {url}"
    assert opened == [url]

    window.messages.put({
        "event": "campaign_formation_missing", "chapter": 41, "stage": 15,
        "errors": [], "diagnosis": "diagnosis.json",
    })
    window.poll()
    window._open_campaign_source()

    assert source.value == ""
    assert opened == [url]


def test_fishing_capture_diagnostic_stays_out_of_module_log():
    window = object.__new__(GameToolWindow)
    window.messages = Queue()
    window.messages.put(
        {
            "event": "capture_diagnostic",
            "kind": "backend_changed",
            "previous": "wgc",
            "backend": "adb",
            "reason": "wgc_timeout",
            "frame_index": 12,
            "capture_ms": 3400.0,
        }
    )
    window.messages.put(
        {
            "event": "capture_diagnostic",
            "kind": "post_click_stale",
            "backend": "adb",
            "frame_index": 13,
            "post_click_ms": 0.0,
            "age_ms": 547.0,
        }
    )
    logs = []
    window.append_log = lambda title, detail, module=None: logs.append((title, detail, module))
    window._apply_update = lambda: None
    window._tick_cozy_schedule = lambda: None
    window.root = SimpleNamespace(after=lambda *args: None)

    window.poll()

    assert logs == []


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


@pytest.mark.parametrize(
    ("worker", "directory"),
    [
        ("run_worker", "output"),
        ("run_cozy_worker", "cozy_farm/output"),
        ("run_fishing_worker", "fishing/output"),
        ("run_campaign_worker", "campaign/output"),
    ],
)
def test_module_worker_error_is_saved_separately(
    tmp_path: Path, monkeypatch, worker: str, directory: str
):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    def fail_discovery():
        raise RuntimeError("LDPlayer discovery failed")

    monkeypatch.setattr("gametool.gui.discover_ldplayer", fail_discovery)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()

    getattr(window, worker)()

    output = tmp_path / directory
    errors = [json.loads(line) for line in (output / "errors.jsonl").read_text().splitlines()]
    assert len(errors) == 1
    assert errors[0]["event"] == "error"
    assert errors[0]["reason"] == "LDPlayer discovery failed"
    assert "RuntimeError: LDPlayer discovery failed" in errors[0]["traceback"]
    assert not (output / "events.jsonl").exists()


def test_campaign_worker_opens_campaign_from_game_home(tmp_path, monkeypatch):
    from gametool.campaign_runtime import CampaignRuntime

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/campaign_captures/game_home_avd.png"))
    assert image is not None
    frame = Frame(image, 0.0, 1)
    runtime = CampaignRuntime(root / "assets")
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    taps = []

    class Source:
        raw_width = 1080
        raw_height = 1920
        captures = 0

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            self.captures += 1
            if self.captures >= 2 and not taps:
                window.campaign_control.stop_event.set()
            return frame

        def stop(self):
            pass

    class Input:
        def __init__(self, adb, source):
            pass

        def tap(self, point):
            taps.append(point)
            window.campaign_control.stop_event.set()

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    monkeypatch.setattr("gametool.gui.sys.platform", "darwin")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer"))
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", Source)
    monkeypatch.setattr("gametool.gui.AdbInput", Input)
    monkeypatch.setattr("gametool.gui.CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker()

    assert len(taps) == 1
    assert 30 <= taps[0].x <= 90
    assert any(event["event"] == "campaign_game_home_entry" for event in window.messages.queue)


def test_campaign_worker_clicks_chapter_map_battle_button(tmp_path, monkeypatch):
    from gametool.campaign import CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_unlock_map.png"))
    assert image is not None
    frame = Frame(image, 0.0, 1)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    taps = []

    class Source:
        raw_width = 1080
        raw_height = 1920
        captures = 0

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            self.captures += 1
            if self.captures >= 3:
                window.campaign_control.stop_event.set()
            return frame

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def tap(point):
        taps.append(point)
        window.campaign_control.stop_event.set()

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    monkeypatch.setattr("gametool.gui.sys.platform", "darwin")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr(
        "gametool.gui.discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer")
    )
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", Source)
    monkeypatch.setattr("gametool.gui.AdbInput", lambda adb, source: SimpleNamespace(tap=tap))
    monkeypatch.setattr(
        "gametool.gui.CampaignRuntimeCache",
        lambda assets: SimpleNamespace(get=lambda: runtime),
    )

    window.run_campaign_worker()

    assert len(taps) == 1
    assert 200 < taps[0].x < 340
    assert 810 < taps[0].y < 880
    assert any(
        event["event"] == "campaign_chapter_battle_entry" for event in window.messages.queue
    )


@pytest.mark.parametrize(
    "fixture,event_name,expected_x,expected_y,bar_visible,hide_banner",
    [
        ("campaign_unlock.png", "campaign_unlock_tap", 421, 567, False, False),
        ("campaign_unlock.png", "campaign_unlock_tap", 421, 567, True, False),
        ("campaign_unlock_badge_340.png", "campaign_unlock_tap", 415, 568, False, False),
        ("campaign_unlock_reward_timeline.png", "campaign_unlock_tap", 202, 538, False, False),
        ("campaign_unlock_reward_timeline.png", "campaign_unlock_tap", 202, 538, True, False),
        ("campaign_unlock_reward_timeline.png", "campaign_reward_close", 270, 919, False, True),
    ],
)
def test_campaign_worker_advances_reward_popups(
    tmp_path, monkeypatch, fixture, event_name, expected_x, expected_y, bar_visible, hide_banner
):
    from gametool.campaign import CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures" / fixture))
    assert image is not None
    if hide_banner:
        image[510:570, 105:300] = 0
    frame = Frame(image, 0.0, 1)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    taps = []

    class Source:
        raw_width = 1080
        raw_height = 1920
        captures = 0

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            self.captures += 1
            if self.captures >= 3:
                window.campaign_control.stop_event.set()
            return frame

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def tap(point):
        taps.append(point)
        window.campaign_control.stop_event.set()

    runtime = SimpleNamespace(
        home=SimpleNamespace(
            deployment_bar_visible=lambda image: bar_visible,
            detect=lambda image: None,
        ),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    monkeypatch.setattr("gametool.gui.sys.platform", "darwin")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", Source)
    monkeypatch.setattr("gametool.gui.AdbInput", lambda adb, source: SimpleNamespace(tap=tap))
    monkeypatch.setattr(
        "gametool.gui.CampaignRuntimeCache",
        lambda assets: SimpleNamespace(get=lambda: runtime),
    )

    window.run_campaign_worker(device=(tmp_path / "adb", "one", "AVD"), output=tmp_path)

    if event_name is None:
        assert taps == []
        assert not any(event["event"] == "campaign_reward_close" for event in window.messages.queue)
    else:
        assert len(taps) == 1
        assert abs(taps[0].x - expected_x) <= 5
        assert abs(taps[0].y - expected_y) <= 5
        assert any(event["event"] == event_name for event in window.messages.queue)


def test_campaign_worker_confirms_reward_before_dismissing_and_closing(tmp_path, monkeypatch):
    from gametool.campaign import CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    fixture_names = (
        "campaign_unlock.png",
        "campaign_unlock_reward_timeline.png",
        "campaign_unlock.png",
        "campaign_unlock_reward_received_331.png",
        "campaign_unlock_reward_received_331.png",
        "campaign_unlock_reward_timeline.png",
        "campaign_unlock_reward_received_331.png",
        "campaign_unlock_reward_timeline.png",
    )
    images = [cv2.imread(str(root / "tests/fixtures" / name)) for name in fixture_names]
    assert all(image is not None for image in images)
    images[-1][510:570, 105:300] = 0
    frames = [Frame(image, float(index), index) for index, image in enumerate(images)]
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    taps = []

    class Source:
        raw_width = 1080
        raw_height = 1920

        def __init__(self, adb):
            self.index = 0

        def start(self):
            pass

        def latest(self):
            frame = frames[min(self.index, len(frames) - 1)]
            self.index += 1
            if self.index > len(frames) + 1:
                window.campaign_control.stop_event.set()
            return frame

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def tap(point):
        taps.append(point)
        if len(taps) == 5:
            window.campaign_control.stop_event.set()

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    monkeypatch.setattr("gametool.gui.sys.platform", "darwin")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", Source)
    monkeypatch.setattr("gametool.gui.AdbInput", lambda adb, source: SimpleNamespace(tap=tap))
    monkeypatch.setattr(
        "gametool.gui.CampaignRuntimeCache",
        lambda assets: SimpleNamespace(get=lambda: runtime),
    )

    window.run_campaign_worker(device=(tmp_path / "adb", "one", "AVD"), output=tmp_path)

    assert len(taps) == 5
    assert abs(taps[0].x - 421) <= 5 and abs(taps[0].y - 567) <= 5
    assert taps[1] == Point(450, 690)
    assert abs(taps[2].x - 202) <= 5 and abs(taps[2].y - 538) <= 5
    assert taps[3] == Point(450, 690)
    assert abs(taps[4].x - 270) <= 5 and abs(taps[4].y - 919) <= 5
    events = [event["event"] for event in window.messages.queue]
    assert events.count("campaign_unlock") == 2
    assert events.index("campaign_unlock_tap") < events.index("campaign_unlock")
    assert events.index("campaign_unlock") < events.index("campaign_reward_dismiss")
    assert events.index("campaign_reward_dismiss") < events.index("campaign_reward_close")


def test_campaign_worker_closes_reward_map_after_popup_auto_dismisses(tmp_path, monkeypatch):
    from gametool import gui
    from gametool.campaign import CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    before = cv2.imread(str(root / "tests/fixtures/campaign_unlock_badge_340.png"))
    after = cv2.imread(str(root / "tests/fixtures/campaign_unlock_after_340.png"))
    assert before is not None and after is not None
    clock = [0.0]
    stopped = [False]
    taps = []
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()

    class StopEvent:
        def is_set(self):
            return stopped[0]

        def set(self):
            stopped[0] = True

        def wait(self, seconds):
            clock[0] += seconds
            return stopped[0]

    class Source:
        raw_width = 1080
        raw_height = 1920

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            return Frame(after if taps else before, clock[0], len(taps))

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def tap(point):
        taps.append(point)
        if len(taps) == 2:
            stopped[0] = True

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gui.sys, "platform", "darwin")
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: SimpleNamespace(tap=tap))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker(device=(tmp_path / "adb", "one", "AVD"), output=tmp_path)

    assert len(taps) == 2
    assert abs(taps[0].x - 415) <= 5 and abs(taps[0].y - 568) <= 5
    assert abs(taps[1].x - 270) <= 5 and abs(taps[1].y - 919) <= 5
    events = [event["event"] for event in window.messages.queue]
    assert events.index("campaign_unlock_tap") < events.index("campaign_unlock")
    assert events.index("campaign_unlock") < events.index("campaign_reward_close")
    assert "campaign_reward_dismiss" not in events
    assert "campaign_unlock_timeout" not in events


def test_campaign_worker_prioritizes_defeat_over_close_button(tmp_path, monkeypatch):
    from gametool import gui
    from gametool.campaign import CampaignRetryDetector, CampaignUnlockDetector
    from gametool.campaign_retry import CampaignRetryOutcome

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_defeat.png"))
    assert image is not None
    frame = Frame(image, 0.0, 1)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    taps = []

    class Source:
        raw_width = 1080
        raw_height = 1920

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            return frame

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def tap(point):
        taps.append(point)
        window.campaign_control.stop_event.set()

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=CampaignRetryDetector(root / "assets/campaign/retry_button.png"),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    monkeypatch.setattr(gui.sys, "platform", "darwin")
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: SimpleNamespace(tap=tap))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))
    monkeypatch.setattr(
        gui, "retry_if_defeated",
        lambda *args: CampaignRetryOutcome(frame, None, "retry_unverified"),
    )

    window.run_campaign_worker(device=(tmp_path / "adb", "one", "AVD"), output=tmp_path)

    assert taps == []
    assert any(
        event["event"] == "campaign_retry"
        and event["reason"] == "retry_unverified"
        and event["stage"] is None
        and event["frame"] == str(tmp_path / "retry_unverified.png")
        for event in window.messages.queue
    )
    assert (tmp_path / "retry_unverified.png").exists()


def test_campaign_worker_waits_for_stage_title_to_settle(tmp_path, monkeypatch):
    from gametool import gui
    from gametool.campaign import CampaignHomeDetector, CampaignStageReader, CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    captures = [
        cv2.imread(str(root / "tests/campaign_captures" / name))
        for name in ("stage_36_11_transient.png", "stage_36_11_settled.png")
    ]
    assert all(image is not None for image in captures)
    stage_reader = CampaignStageReader(root / "assets")
    assert stage_reader.read(captures[0]) is None
    assert stage_reader.read(captures[1]) == (36, 11)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = DesktopControl()
    requested = []

    class Source:
        raw_width = 1080
        raw_height = 1920
        index = 0

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            image = captures[min(self.index, 1)]
            self.index += 1
            return Frame(image, 0.0, self.index)

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def formation(stage):
        requested.append(stage)
        return SimpleNamespace(formation=None, errors=())

    runtime = SimpleNamespace(
        home=CampaignHomeDetector(root / "assets/campaign/home_reference.png"),
        stage=stage_reader,
        formation=formation,
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    monkeypatch.setattr(gui.sys, "platform", "darwin")
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: SimpleNamespace(tap=lambda point: None))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker(device=(tmp_path / "adb", "one", "AVD"), output=tmp_path)

    assert requested == ["36-11"]
    assert any(event["event"] == "campaign_formation_missing" for event in window.messages.queue)
    assert not any(event["event"] == "campaign_stage_unknown" for event in window.messages.queue)


def test_campaign_worker_retries_still_visible_chapter_battle_button_with_adb(tmp_path, monkeypatch):
    from gametool import gui
    from gametool.campaign import CampaignUnlockDetector

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/fixtures/campaign_unlock_map.png"))
    assert image is not None
    frame = Frame(image, 0.0, 1)
    clock = [0.0]
    stopped = [False]
    taps = []
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()

    class StopEvent:
        def is_set(self):
            return stopped[0]

        def set(self):
            stopped[0] = True

        def wait(self, seconds):
            clock[0] += seconds
            return stopped[0]

    class Source:
        raw_width = 1080
        raw_height = 1920
        window_valid = True

        def __init__(self, *args, **kwargs):
            self.running = False
            self.captured = False

        def start(self):
            self.running = True

        def latest(self):
            assert self.running
            self.captured = True
            return frame

        def stop(self):
            self.running = False

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def input_for(backend, source=None):
        def tap(point):
            if backend == "adb":
                assert source is not None and source.captured
            taps.append((backend, point))
            if backend == "adb":
                stopped[0] = True

        return SimpleNamespace(tap=tap)

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=CampaignUnlockDetector(root / "assets/campaign"),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gui.sys, "platform", "win32")
    monkeypatch.setattr(gui, "discover_ldplayer", lambda: (tmp_path / "adb", "one", "clone 22kg team"))
    monkeypatch.setattr(gui, "find_ldplayer_windows", lambda: [SimpleNamespace(hwnd=42)])
    selected_windows = []

    def locate_viewport(*, root_hwnd):
        selected_windows.append(root_hwnd)
        return object()

    monkeypatch.setattr(gui, "locate_viewport", locate_viewport)
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "WgcSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: input_for("adb", source))
    monkeypatch.setattr(gui, "PostMessageInput", lambda viewport, delay_s: input_for("window"))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker(output=tmp_path / "campaign/output")

    assert [backend for backend, _ in taps] == ["window", "adb"]
    assert all(200 < point.x < 340 and 810 < point.y < 880 for _, point in taps)
    assert clock[0] >= 2
    assert selected_windows == [42]


def test_campaign_worker_retries_still_visible_boss_button_with_adb(tmp_path, monkeypatch):
    from gametool import gui
    from gametool.campaign import CampaignBossEntryDetector

    root = Path(__file__).resolve().parents[1]
    image = cv2.imread(str(root / "tests/campaign_captures/chapter_31_70_boss_button.png"))
    assert image is not None
    frame = Frame(image, 0.0, 1)
    boss = CampaignBossEntryDetector(root / "assets/campaign/boss_button.png")
    assert boss.detect(image) is not None
    clock = [0.0]
    stopped = [False]
    taps = []
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()

    class StopEvent:
        def is_set(self):
            return stopped[0]

        def set(self):
            stopped[0] = True

        def wait(self, seconds):
            clock[0] += seconds
            return stopped[0]

    class Source:
        raw_width = 1080
        raw_height = 1920
        window_valid = True

        def __init__(self, *args, **kwargs):
            self.running = False

        def start(self):
            self.running = True

        def latest(self):
            return frame

        def stop(self):
            self.running = False

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def input_for(backend):
        def tap(point):
            taps.append((backend, point))
            if backend == "adb":
                stopped[0] = True

        return SimpleNamespace(tap=tap)

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(detect=lambda image: None),
        boss=boss,
        auto_battle=SimpleNamespace(detect=lambda image: False),
        unlock=SimpleNamespace(
            reward_received=lambda image: False,
            unlock_button=lambda image: None,
            battle_button=lambda image: None,
            close_button=lambda image: None,
        ),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gui.sys, "platform", "win32")
    monkeypatch.setattr(gui, "discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer"))
    monkeypatch.setattr(gui, "find_ldplayer_windows", lambda: [SimpleNamespace(hwnd=42)])
    monkeypatch.setattr(gui, "locate_viewport", lambda *, root_hwnd: object())
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "WgcSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: input_for("adb"))
    monkeypatch.setattr(gui, "PostMessageInput", lambda viewport, delay_s: input_for("window"))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker(output=tmp_path / "campaign/output")

    assert [backend for backend, _ in taps] == ["window", "adb"]
    assert all(200 < point.x < 300 and 810 < point.y < 880 for _, point in taps)
    assert clock[0] >= 2


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_campaign_worker_retries_continue_until_victory_screen_disappears(
    tmp_path, monkeypatch, platform
):
    from gametool import gui
    from gametool.campaign import CampaignContinueDetector

    root = Path(__file__).resolve().parents[1]
    victory = cv2.imread(str(root / "tests/fixtures/campaign_victory.png"))
    assert victory is not None
    next_screen = np.zeros_like(victory)
    clock = [0.0]
    taps = []
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()

    class StopEvent:
        def is_set(self):
            return any(
                event["event"] == "campaign_continue_confirmed"
                for event in window.messages.queue
            )

        def wait(self, seconds):
            clock[0] += seconds
            return self.is_set()

    class Source:
        raw_width = 1080
        raw_height = 1920
        window_valid = True

        def __init__(self, *args, **kwargs):
            self.running = False

        def start(self):
            self.running = True

        def latest(self):
            image = victory if len(taps) < 2 else next_screen
            return Frame(image, clock[0], len(taps))

        def stop(self):
            self.running = False

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    def input_for(backend):
        def tap(point):
            assert not any(
                event["event"] == "campaign_continue_confirmed"
                for event in window.messages.queue
            )
            taps.append((backend, clock[0], point))

        return SimpleNamespace(tap=tap)

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        game_home_battle=SimpleNamespace(detect=lambda image: None),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=CampaignContinueDetector(root / "assets/campaign/continue_button.png"),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: False),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gui.sys, "platform", platform)
    monkeypatch.setattr(gui, "discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer"))
    monkeypatch.setattr(gui, "find_ldplayer_windows", lambda: [SimpleNamespace(hwnd=42)])
    monkeypatch.setattr(gui, "locate_viewport", lambda *, root_hwnd: object())
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "WgcSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: input_for("adb"))
    monkeypatch.setattr(gui, "PostMessageInput", lambda viewport, delay_s: input_for("window"))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))

    window.run_campaign_worker(output=tmp_path / "campaign/output")

    assert [backend for backend, _, _ in taps] == (
        ["window", "adb"] if platform == "win32" else ["adb", "adb"]
    )
    assert taps[1][1] - taps[0][1] >= 2
    assert [
        event["attempt"]
        for event in window.messages.queue
        if event["event"] == "campaign_continue"
    ] == [1, 2]
    assert [
        event["attempts"]
        for event in window.messages.queue
        if event["event"] == "campaign_continue_confirmed"
    ] == [2]


@pytest.mark.parametrize("battle_until", [0, 80])
def test_campaign_worker_uses_separate_transition_and_battle_timeouts(
    tmp_path, monkeypatch, battle_until
):
    from gametool import gui
    from gametool.core import Point

    clock = [0.0]
    waits = []
    taps = []
    victory = np.full((960, 540, 3), 1, np.uint8)
    battle = np.full((960, 540, 3), 2, np.uint8)
    transition = np.full((960, 540, 3), 3, np.uint8)

    class StopEvent:
        def is_set(self):
            return clock[0] >= 700

        def wait(self, seconds):
            waits.append(seconds)
            clock[0] += seconds
            return False

    class Source:
        raw_width = 1080
        raw_height = 1920

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            image = victory if not taps else battle if clock[0] < battle_until else transition
            return Frame(image, clock[0], len(waits))

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    runtime = SimpleNamespace(
        home=SimpleNamespace(deployment_bar_visible=lambda image: False),
        stage=SimpleNamespace(read=lambda image: None),
        retry_button=SimpleNamespace(detect=lambda image: None),
        continue_button=SimpleNamespace(
            detect=lambda image: Point(400, 900) if image is victory else None
        ),
        boss=SimpleNamespace(detect=lambda image: None),
        auto_battle=SimpleNamespace(detect=lambda image: image is battle),
        save_diagnosis=lambda *args: tmp_path / "diagnosis.json",
    )
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr("gametool.gui.sys.platform", "darwin")
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer"))
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", Source)
    monkeypatch.setattr(
        "gametool.gui.AdbInput",
        lambda adb, source: SimpleNamespace(tap=taps.append),
    )
    monkeypatch.setattr(
        "gametool.gui.CampaignRuntimeCache",
        lambda assets: SimpleNamespace(get=lambda: runtime),
    )
    monkeypatch.setattr("gametool.gui.retry_if_defeated", lambda *args, **kwargs: None)

    window.run_campaign_worker()

    assert taps == [Point(400, 900)]
    assert (
        59.5 <= clock[0] <= 60
        if battle_until == 0
        else 600 <= clock[0] <= 601
    )
    assert waits and all(seconds == pytest.approx(0.5) for seconds in waits)
    assert any(
        event["event"] == (
            "campaign_deployment_timeout" if battle_until == 0 else "campaign_battle_timeout"
        )
        for event in window.messages.queue
    )


@pytest.mark.parametrize("end_screen", ("deployment", "game_home"))
def test_campaign_worker_keeps_battle_state_when_speed_icon_is_missed(
    tmp_path, monkeypatch, end_screen
):
    from gametool import gui
    from gametool.campaign_arrange import BattleOutcome
    from gametool.campaign_direct_deploy import DirectDeploymentOutcome
    from gametool.campaign_runtime import CampaignRuntime
    from gametool.core import Point

    root = Path(__file__).resolve().parents[1]
    battle = cv2.imread(str(root / "tests/fixtures/campaign_36-69_battle.png"))
    deployment = cv2.imread(str(root / "tests/fixtures/campaign_36-69_deployment.png"))
    game_home = cv2.imread(str(root / "tests/campaign_captures/game_home_avd.png"))
    assert battle is not None and deployment is not None and game_home is not None
    runtime = CampaignRuntime(root / "assets")
    runtime.unlock = None
    monkeypatch.setattr(runtime.auto_battle, "detect", lambda image: False)
    original_game_home_detect = runtime.game_home_battle.detect
    monkeypatch.setattr(
        runtime.game_home_battle,
        "detect",
        lambda image: Point(60, 900) if image is battle else original_game_home_detect(image),
    )
    monkeypatch.setattr(runtime.retry_button, "detect", lambda image: None)
    monkeypatch.setattr(runtime.continue_button, "detect", lambda image: None)
    monkeypatch.setattr(runtime.boss, "detect", lambda image: None)
    clock = [0.0]
    started = [False]
    taps = []
    formation_calls = []

    class StopEvent:
        def is_set(self):
            return bool(taps) or clock[0] >= 100

        def wait(self, seconds):
            clock[0] += seconds
            return False

    class Source:
        raw_width = 1080
        raw_height = 1920

        def __init__(self, adb):
            pass

        def start(self):
            pass

        def latest(self):
            image = (
                deployment if not started[0]
                else battle if clock[0] < 80
                else deployment if end_screen == "deployment"
                else game_home
            )
            return Frame(image, clock[0], round(clock[0] * 2))

        def stop(self):
            pass

    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    formation = SimpleNamespace(level="Lv.965", source_url="", board=((None,) * 5,) * 5)

    def get_formation(stage):
        formation_calls.append(stage)
        return SimpleNamespace(
            formation=formation if len(formation_calls) == 1 else None,
            errors=(),
            provider="test",
        )

    monkeypatch.setattr(runtime, "formation", get_formation)
    monkeypatch.setattr(runtime, "save_diagnosis", lambda *args: tmp_path / "diagnosis.json")
    monkeypatch.setattr(gui.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(gui.sys, "platform", "darwin")
    monkeypatch.setattr(gui, "data_root", lambda: tmp_path)
    monkeypatch.setattr(gui, "discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer"))
    monkeypatch.setattr(gui, "AdbClient", Adb)
    monkeypatch.setattr(gui, "AdbFrameSource", Source)
    monkeypatch.setattr(gui, "AdbInput", lambda adb, source: SimpleNamespace(tap=taps.append))
    monkeypatch.setattr(gui, "CampaignRuntimeCache", lambda assets: SimpleNamespace(get=lambda: runtime))
    monkeypatch.setattr(gui, "formation_signature", lambda lookup: ((3, 1, "test"),))
    monkeypatch.setattr(gui, "retry_if_defeated", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        gui,
        "deploy_formation_direct",
        lambda frame, *args, **kwargs: DirectDeploymentOutcome(frame, ("test",)),
    )

    def start_battle(*args):
        started[0] = True
        return BattleOutcome(Frame(battle, clock[0], 1), True)

    monkeypatch.setattr(gui, "start_auto_battle", start_battle)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.campaign_control = SimpleNamespace(stop_event=StopEvent())

    window.run_campaign_worker(output=tmp_path / "campaign/output")

    events = [event["event"] for event in window.messages.queue]
    assert formation_calls == (["36-69", "36-69"] if end_screen == "deployment" else ["36-69"])
    assert clock[0] >= 80
    if end_screen == "deployment":
        assert taps == []
        assert "campaign_formation_missing" in events
        assert "campaign_game_home_entry" not in events
    else:
        assert len(taps) == 1
        assert clock[0] >= 83
        assert "campaign_game_home_entry" in events
        assert "campaign_formation_missing" not in events
    assert "campaign_deployment_timeout" not in events
    assert "campaign_battle_timeout" not in events


def test_shared_button_opens_selected_modules_log_directory(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    opened = []
    monkeypatch.setattr("gametool.gui.subprocess.Popen", lambda args: opened.append(args))
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        for index, directory in enumerate(
            ("output", "fishing/output", "campaign/output")
        ):
            window.notebook.select(window.notebook.tabs()[index])
            window.open_logs_button.invoke()
            assert (tmp_path / directory).is_dir()
            assert opened[-1][-1] == str(tmp_path / directory)
    finally:
        root.destroy()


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
    window.append_log = lambda event, details, **kwargs: None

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
    window.append_log = lambda event, details, **kwargs: None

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
        {"event": "retry", "reason": "session paused", "attempt": 2, "max": 5, "delay_ms": 3000}
    )
    window.poll()
    assert "2/5" in window.status_var.value
    assert "3000 ms" in window.status_var.value

    window.messages.put({"event": "retry_exhausted", "reason": "session paused", "attempts": 5})
    window.poll()
    assert "5" in window.status_var.value
    assert logs[-1][0] == "Hết lượt thử"


def test_campaign_third_loss_shows_dialog(monkeypatch):
    from gametool import gui

    class Status:
        value = ""

        def set(self, value):
            self.value = value

    class Root:
        def after(self, delay, callback):
            pass

    window = GameToolWindow.__new__(GameToolWindow)
    window.campaign_status_var = Status()
    window.root = Root()
    window.messages = Queue()
    window.append_log = lambda *args, **kwargs: None
    window._apply_update = lambda: None
    window._tick_cozy_schedule = lambda: None
    dialogs = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *args, **kwargs: dialogs.append(args))

    window.messages.put({
        "event": "campaign_retry", "stage": "36-5", "losses": 3, "reason": "loss_limit"
    })
    window.poll()

    assert window.campaign_status_var.value == "Dừng ải 36-5 · đã thua 3 lần"
    assert dialogs == [("Chiến dịch đã dừng", "Ải 36-5 đã thua 3 lần. Tool đã dừng.")]


def test_gui_hides_cozy_farm_tab(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        root.deiconify()
        root.update()
        assert window.update_button.winfo_ismapped()
        assert window.cancel_update_button.winfo_ismapped()
        assert window.update_progress.winfo_ismapped()
        assert window.update_button.winfo_width() > 1
        assert window.update_progress.winfo_height() > 1
        labels = [window.notebook.tab(tab, "text") for tab in window.notebook.tabs()]
        assert labels == ["Phiêu Lưu Cổ Vật", "Câu Cá", "Chiến dịch"]
        assert window.standard_label.cget("text") == "LDPlayer · 1080 × 1920 · 480 DPI"
        assert window.campaign_start_button.cget("text") == "Start"
        assert window.campaign_stop_button.instate(["disabled"])
        assert window.campaign_customize_button.cget("text") == "Tùy chỉnh"
        assert window.campaign_stage_var.get() == "Đội hình đề xuất: chưa đọc mã màn"
        window.notebook.select(window.notebook.tabs()[1])
        root.update()
        assert window.update_button.winfo_ismapped()

        window.notebook.select(window.notebook.tabs()[0])
        assert window.apply() is True
        assert len(window.log.get_children()) == 1
    finally:
        root.destroy()


def test_gui_poll_does_not_run_cozy_farm_schedule():
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window._apply_update = lambda: None
    window._tick_cozy_schedule = lambda: pytest.fail("CozyFarm schedule ran")
    window.root = SimpleNamespace(after=lambda *args: None)

    window.poll()


def test_campaign_images_and_log_are_visible_together(tmp_path: Path, monkeypatch):
    from gametool.campaign_formations import resolve_campaign_positions

    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        root.geometry("940x760")
        window.notebook.select(window.notebook.tabs()[2])
        assets = Path(__file__).resolve().parents[1] / "assets"
        window._campaign_editor.load("35-35", resolve_campaign_positions("35-35", assets))
        window._render_campaign_board()
        root.deiconify()
        root.update()

        assert window.campaign_cells[2][0].cget("image")
        assert window.campaign_cells[2][0].cget("text") == ""
        assert window.campaign_log.winfo_ismapped()
        assert window.campaign_log.winfo_width() >= 350
        assert window.campaign_log.winfo_height() >= 150
        window.campaign_customize_button.invoke()
        assert window.campaign_customize_button.cget("text") == "Dùng đề xuất"
        assert window._campaign_editor.manual_enabled
    finally:
        window._campaign_images.clear()
        del window
        root.destroy()
        gc.collect()


@pytest.mark.parametrize(
    ("manual", "expected"),
    [
        (False, "Bấm Tùy chỉnh để chọn Tatari cho từng ô."),
        (True, "Bấm Start để đọc mã màn và nạp đội hình, sau đó chọn ô này."),
    ],
)
def test_campaign_cell_explains_why_selection_is_unavailable_before_stage_load(
    monkeypatch, manual, expected
):
    messages = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showinfo",
        lambda title, message, parent: messages.append((title, message)),
    )
    window = GameToolWindow.__new__(GameToolWindow)
    window._campaign_editor = CampaignFormationSelection()
    window._campaign_editor.manual_enabled = manual
    window.worker = None
    window.root = object()

    window._choose_campaign_cell(0, 0)

    assert messages == [("Chưa có đội hình", expected)]


def test_campaign_picker_shows_one_image_per_family_and_filters_elements():
    from tkinter import ttk

    from gametool.campaign_formations import BundledFormationProvider, FormationLookup
    from gametool.tatari_assets import TatariCatalog

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        GameToolWindow._configure_style(root)
        assets = Path(__file__).resolve().parents[1] / "assets"
        catalog = TatariCatalog(assets)
        editor = CampaignFormationSelection()
        editor.load(
            "35-35", FormationLookup(BundledFormationProvider(assets).get(35, 35), "test", ())
        )
        editor.manual_enabled = True
        window = GameToolWindow.__new__(GameToolWindow)
        window.root = root
        window.worker = None
        window._campaign_waiting_for_edit = False
        window._campaign_editor = editor
        window._campaign_catalog = catalog
        window._render_campaign_board = lambda: None

        window._choose_campaign_cell(0, 0)
        root.update()
        dialog = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        def cards():
            return [
                widget for widget in descendants(dialog)
                if isinstance(widget, tk.Frame) and str(widget.cget("highlightthickness")) == "2"
            ]

        assert len(cards()) == 71
        water = next(
            widget for widget in descendants(dialog)
            if isinstance(widget, tk.Button) and widget.cget("text") == "Nước"
        )
        water.invoke()
        root.update()
        assert len(cards()) == 14
        all_filter = next(
            widget for widget in descendants(dialog)
            if isinstance(widget, tk.Button) and widget.cget("text") == "Tất cả"
        )
        all_filter.invoke()
        search = next(widget for widget in descendants(dialog) if isinstance(widget, ttk.Entry))
        search.insert(0, "firecoil")
        root.update()
        assert len(cards()) == 1
        assert any(
            isinstance(widget, tk.Label) and widget.cget("text") == "Charflutter"
            for widget in descendants(dialog)
        )
        cards()[0].event_generate("<Button-1>")
        root.update()
        lookup = editor.active_lookup()
        assert lookup.formation is not None
        assert lookup.formation.board[0][0].family == "Ashlarva"
    finally:
        root.destroy()


def test_cozy_worker_rejects_nonstandard_frame_before_creating_runner(tmp_path: Path, monkeypatch):
    class Adb:
        def __init__(self, path, serial):
            pass

        def display_density(self):
            return 480

    class Source:
        raw_width = 1080
        raw_height = 2400

        def start(self):
            pass

        def latest(self):
            return Frame(np.zeros((1200, 540, 3), np.uint8), 0.0, 1)

        def stop(self):
            pass

    monkeypatch.setattr(
        "gametool.gui.discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer")
    )
    monkeypatch.setattr("gametool.gui.AdbClient", Adb)
    monkeypatch.setattr("gametool.gui.AdbFrameSource", lambda adb, normalizer=None: Source())
    monkeypatch.setattr("gametool.gui.find_ldplayer_windows", lambda: [SimpleNamespace(hwnd=1)])
    monkeypatch.setattr(
        "gametool.gui.LdPlayerZoom", lambda hwnd: SimpleNamespace(zoom_out=lambda: None)
    )
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.cozy_control = DesktopControl()
    window.cozy_uids = ("33212285",)
    window.cozy_min_growth_percent = 220
    window._compile_runner = lambda *args: pytest.fail("runner created before resolution check")

    window.run_cozy_worker()

    events = list(window.messages.queue)
    assert events[-2]["event"] == "preflight_error"
    assert events[-2]["reason"] == "LDPlayer must be 1080x1920; actual framebuffer is 1080x2400"
    assert "traceback" not in events[-2]


def test_cozy_worker_searches_on_real_standard_avd_frames(tmp_path: Path, monkeypatch):
    fixtures = Path(__file__).parent / "fixtures"
    home = (fixtures / "cozy_farm_avd_home.png").read_bytes()
    support_list = (fixtures / "cozy_farm_avd_step2.png").read_bytes()
    search_dialog = (fixtures / "cozy_farm_avd_step3.png").read_bytes()
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.cozy_control = DesktopControl()
    window.cozy_uids = ("33212285",)
    window.cozy_min_growth_percent = 220
    adbs = []

    class FakeAdb:
        def __init__(self, path, serial):
            self.taps = []
            self.replacements = []
            self.captures = 0
            adbs.append(self)

        def display_density(self):
            return 480

        def device_state(self):
            return "device"

        def screencap(self):
            self.captures += 1
            if self.captures > 250:
                window.cozy_control.stop_event.set()
            if len(self.taps) == 0:
                return home
            if len(self.taps) == 1:
                return support_list
            return search_dialog

        def tap(self, x, y):
            self.taps.append((x, y))
            if len(self.taps) == 3:
                window.cozy_control.stop_event.set()

        def replace_text(self, x, y, value):
            self.replacements.append((x, y, value))

    monkeypatch.setattr(
        "gametool.gui.discover_ldplayer", lambda: (tmp_path / "adb", "one", "LDPlayer")
    )
    monkeypatch.setattr("gametool.gui.AdbClient", FakeAdb)
    monkeypatch.setattr("gametool.gui.find_ldplayer_windows", lambda: [SimpleNamespace(hwnd=1)])
    monkeypatch.setattr(
        "gametool.gui.LdPlayerZoom", lambda hwnd: SimpleNamespace(zoom_out=lambda: None)
    )
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    window.run_cozy_worker()

    assert len(adbs[0].taps) == 3, list(window.messages.queue)
    assert adbs[0].replacements[0][2] == "33212285"
    assert (tmp_path / "cozy_farm/output/events.jsonl").exists()


def test_cozy_save_button_applies_uids_and_reloads_them(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_uid_text.delete("1.0", "end")
        window.cozy_uid_text.insert("1.0", "30623618,\n12200354")
        window.cozy_growth_var.set("300")
        window.cozy_schedule_var.set(True)
        window.cozy_times_var.set("01:30, 07:00")

        window.cozy_save_button.invoke()

        assert window.cozy_uids == ("30623618", "12200354")
        assert window.cozy_min_growth_percent == 300
        assert window.cozy_schedule_enabled is True
        assert window.cozy_schedule_times == ("01:30", "07:00")
        assert "Đã lưu" in window.cozy_status_var.get()
        assert json.loads((tmp_path / "cozy_farm/settings.json").read_text()) == {
            "uids": ["30623618", "12200354"],
            "min_growth_percent": 300,
            "schedule_enabled": True,
            "schedule_times_utc": ["01:30", "07:00"],
        }
    finally:
        root.destroy()

    reopened = tk.Tk()
    reopened.withdraw()
    try:
        window = GameToolWindow(reopened)
        assert window.cozy_uid_text.get("1.0", "end").strip() == "30623618,12200354"
        assert window.cozy_growth_var.get() == "300"
        assert window.cozy_schedule_var.get() is True
        assert window.cozy_times_var.get() == "01:30, 07:00"
    finally:
        reopened.destroy()


def test_cozy_save_rejects_invalid_edit_without_changing_applied_uids(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    errors = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showerror",
        lambda title, message, parent: errors.append((title, message)),
    )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_uid_text.delete("1.0", "end")
        window.cozy_uid_text.insert("1.0", "30623618,invalid")

        window.cozy_save_button.invoke()

        assert window.cozy_uids == ("33212285", "30623618", "12200354")
        assert errors and errors[0][0] == "Cấu hình CozyFarm không hợp lệ"
        assert not (tmp_path / "cozy_farm/settings.json").exists()
    finally:
        root.destroy()


def test_cozy_start_requires_saving_edited_uid_list(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    errors = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showerror",
        lambda title, message, parent: errors.append((title, message)),
    )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_uid_text.delete("1.0", "end")
        window.cozy_uid_text.insert("1.0", "12200354")

        window.start_cozy()

        assert window.worker is None
        assert errors and "Lưu cấu hình" in errors[0][1]
        assert not (tmp_path / "cozy_farm/settings.json").exists()
    finally:
        root.destroy()


def test_cozy_start_requires_saving_edited_growth_threshold(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    errors = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showerror",
        lambda title, message, parent: errors.append((title, message)),
    )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_growth_var.set("300")

        window.start_cozy()

        assert window.worker is None
        assert errors and "Lưu" in errors[0][1]
    finally:
        root.destroy()


def test_cozy_start_requires_saving_edited_utc_schedule(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    errors = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showerror",
        lambda title, message, parent: errors.append((title, message)),
    )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_schedule_var.set(True)

        window.start_cozy()

        assert window.worker is None
        assert errors and "Lưu cấu hình" in errors[0][1]
    finally:
        root.destroy()


def test_cozy_utc_scheduler_runs_once_per_saved_slot_across_restarts(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    launched = []
    logs = []

    def window():
        instance = GameToolWindow.__new__(GameToolWindow)
        instance.cozy_schedule_enabled = True
        instance.cozy_schedule_times = ("00:00", "07:00")
        instance._last_cozy_schedule_slot = load_last_utc_slot(
            tmp_path / "cozy_farm/schedule_state.json"
        )
        instance.worker = None
        instance._update_blocked = False
        instance.append_log = lambda event, details, **kwargs: logs.append((event, details))
        instance.start_cozy = lambda scheduled=False: launched.append(scheduled)
        return instance

    first = window()
    local_0700 = datetime(2026, 11, 20, 7, 0, tzinfo=timezone(timedelta(hours=7)))
    first._tick_cozy_schedule(local_0700)
    first._tick_cozy_schedule(local_0700.replace(second=30))
    assert launched == [True]

    restarted = window()
    restarted._tick_cozy_schedule(local_0700.replace(second=45))
    restarted._tick_cozy_schedule(datetime(2026, 11, 20, 7, 0, tzinfo=UTC))
    assert launched == [True, True]
    assert load_last_utc_slot(tmp_path / "cozy_farm/schedule_state.json") == ("2026-11-20T07:00Z")

    restarted._tick_cozy_schedule(datetime(2026, 11, 21, 0, 0, tzinfo=UTC))
    assert launched == [True, True, True]
    assert load_last_utc_slot(tmp_path / "cozy_farm/schedule_state.json") == ("2026-11-21T00:00Z")


def test_cozy_utc_scheduler_skips_busy_slot_and_disabled_schedule(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)

    class Worker:
        running = True

        def is_alive(self):
            return self.running

    window = GameToolWindow.__new__(GameToolWindow)
    window.cozy_schedule_enabled = False
    window.cozy_schedule_times = ("00:00", "07:00")
    window._last_cozy_schedule_slot = None
    window.worker = Worker()
    window._update_blocked = False
    logs = []
    launched = []
    window.append_log = lambda event, details, **kwargs: logs.append((event, details))
    window.start_cozy = lambda scheduled=False: launched.append(scheduled)
    slot = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)

    window._tick_cozy_schedule(slot)
    assert load_last_utc_slot(tmp_path / "cozy_farm/schedule_state.json") is None

    window.cozy_schedule_enabled = True
    window._tick_cozy_schedule(slot)
    window.worker.running = False
    window._tick_cozy_schedule(slot.replace(second=30))

    assert launched == []
    assert load_last_utc_slot(tmp_path / "cozy_farm/schedule_state.json") == ("2026-11-20T00:00Z")
    assert any("bỏ qua" in detail.lower() for _, detail in logs)


def test_cozy_utc_scheduler_rejects_same_slot_in_second_app_window(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    starts = []

    def window():
        instance = GameToolWindow.__new__(GameToolWindow)
        instance.cozy_schedule_enabled = True
        instance.cozy_schedule_times = ("00:00", "07:00")
        instance._last_cozy_schedule_slot = None
        instance.worker = None
        instance._update_blocked = False
        instance.append_log = lambda event, details, **kwargs: None
        instance.start_cozy = lambda scheduled=False: starts.append(scheduled)
        return instance

    first, second = window(), window()
    slot = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    first._tick_cozy_schedule(slot)
    second._tick_cozy_schedule(slot)

    assert starts == [True]


def test_cozy_utc_scheduler_does_not_repeat_earlier_slot_after_clock_rollback(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    window = GameToolWindow.__new__(GameToolWindow)
    window.cozy_schedule_enabled = True
    window.cozy_schedule_times = ("00:00", "07:00")
    window._last_cozy_schedule_slot = None
    window.worker = None
    window._update_blocked = False
    window.append_log = lambda event, details, **kwargs: None
    starts = []
    window.start_cozy = lambda scheduled=False: starts.append(scheduled)

    window._tick_cozy_schedule(datetime(2026, 11, 20, 0, 0, tzinfo=UTC))
    window._tick_cozy_schedule(datetime(2026, 11, 20, 7, 0, tzinfo=UTC))
    window._tick_cozy_schedule(datetime(2026, 11, 20, 0, 0, tzinfo=UTC))

    assert starts == [True, True]


def test_scheduled_cozy_start_uses_saved_settings_while_fields_are_edited(
    tmp_path: Path, monkeypatch
):
    class Button:
        def configure(self, **kwargs):
            pass

    class Status:
        def set(self, value):
            pass

    class Thread:
        def __init__(self, **kwargs):
            self.target = kwargs["target"]
            self.started = False

        def start(self):
            self.started = True

        def is_alive(self):
            return self.started

    monkeypatch.setattr("gametool.gui.threading.Thread", Thread)
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    window = GameToolWindow.__new__(GameToolWindow)
    window.worker = None
    window._update_blocked = False
    window.control = DesktopControl()
    window.cozy_control = DesktopControl()
    window.start_button = Button()
    window.cozy_start_button = Button()
    window.cozy_save_button = Button()
    window.cozy_stop_button = Button()
    window.cozy_status_var = Status()
    window.cozy_uids = ("33212285",)
    window.cozy_uid_text = type("Text", (), {"get": lambda self, start, end: "invalid"})()
    window.cozy_growth_var = type("Value", (), {"get": lambda self: "invalid"})()
    logs = []
    window.append_log = lambda event, details: logs.append((event, details))

    window.start_cozy(scheduled=True)

    assert window.worker.started
    assert window.active_module == "cozy_farm"
    assert logs[0][0] == "Lịch"


def test_cozy_rejects_invalid_uid_list_before_starting(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    errors = []
    monkeypatch.setattr(
        "gametool.gui.messagebox.showerror",
        lambda title, message, parent: errors.append((title, message)),
    )
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        window.cozy_uid_text.delete("1.0", "end")
        window.cozy_uid_text.insert("1.0", "33212285,invalid")

        window.start_cozy()

        assert window.worker is None
        assert errors and errors[0][0] == "Cấu hình CozyFarm không hợp lệ"
        assert not (tmp_path / "cozy_farm/settings.json").exists()
    finally:
        root.destroy()


def test_adventure_clear_logs_keeps_running_cozy_and_its_log(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    monkeypatch.setattr("gametool.gui.PUBLIC_KEYS", {})
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Tk display unavailable")
    root.withdraw()
    try:
        window = GameToolWindow(root)
        (tmp_path / "output").mkdir()
        (tmp_path / "output/events.jsonl").write_text("adventure", encoding="utf-8")
        (tmp_path / "cozy_farm/output").mkdir(parents=True)
        (tmp_path / "cozy_farm/output/events.jsonl").write_text("cozy", encoding="utf-8")
        window.log.insert("", "end", values=("12:00", "Adventure", "old"))
        window.cozy_log.insert("", "end", values=("12:00", "Cozy", "keep"))
        window.active_module = "cozy_farm"
        window.worker = type("Worker", (), {"is_alive": lambda self: True})()

        window.clear_logs()

        assert not window.cozy_control.stop_event.is_set()
        assert not (tmp_path / "output").exists()
        assert (tmp_path / "cozy_farm/output/events.jsonl").read_text() == "cozy"
        assert len(window.log.get_children()) == 0
        assert len(window.cozy_log.get_children()) == 1
    finally:
        root.destroy()


def test_cozy_start_does_not_replace_active_adventure_worker():
    class Worker:
        def is_alive(self):
            return True

    window = GameToolWindow.__new__(GameToolWindow)
    window.worker = Worker()
    window.active_module = "artifact_adventure"

    window.start_cozy()

    assert window.active_module == "artifact_adventure"


def test_cozy_start_launches_one_worker_and_disables_both_start_buttons(
    tmp_path: Path, monkeypatch
):
    class Button:
        def __init__(self):
            self.state = "normal"

        def configure(self, **kwargs):
            self.state = kwargs["state"]

    class Status:
        def set(self, value):
            pass

    class Thread:
        started = False

        def __init__(self, **kwargs):
            self.target = kwargs["target"]

        def start(self):
            self.started = True

        def is_alive(self):
            return self.started

    monkeypatch.setattr("gametool.gui.threading.Thread", Thread)
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    window = GameToolWindow.__new__(GameToolWindow)
    window.worker = None
    window._update_blocked = False
    window.control = DesktopControl()
    window.cozy_control = DesktopControl()
    window.start_button = Button()
    window.cozy_start_button = Button()
    window.cozy_save_button = Button()
    window.cozy_stop_button = Button()
    window.cozy_status_var = Status()
    window.cozy_uids = ("33212285", "30623618")
    window.cozy_min_growth_percent = 220
    window.cozy_growth_var = type("Value", (), {"get": lambda self: "220"})()
    window.cozy_schedule_enabled = False
    window.cozy_schedule_times = ("00:00", "07:00")
    window.cozy_schedule_var = type("Value", (), {"get": lambda self: False})()
    window.cozy_times_var = type("Value", (), {"get": lambda self: "00:00, 07:00"})()
    window.cozy_uid_text = type(
        "Text", (), {"get": lambda self, start, end: "33212285, 30623618"}
    )()
    window.append_log = lambda event, details: None

    window.start_cozy()

    assert window.active_module == "cozy_farm"
    assert window.worker.started
    assert window.start_button.state == "disabled"
    assert window.cozy_start_button.state == "disabled"
    assert window.cozy_save_button.state == "disabled"
    assert window.cozy_stop_button.state == "normal"
    assert window.cozy_uids == ("33212285", "30623618")
    assert not (tmp_path / "cozy_farm/settings.json").exists()


def test_cozy_stop_only_sets_its_control_event():
    class Button:
        def configure(self, **kwargs):
            pass

    class Status:
        def set(self, value):
            pass

    window = GameToolWindow.__new__(GameToolWindow)
    window.active_module = "cozy_farm"
    window.control = DesktopControl()
    window.cozy_control = DesktopControl()
    window.cozy_stop_button = Button()
    window.cozy_status_var = Status()
    window.append_log = lambda event, details: None

    window.stop()

    assert window.cozy_control.stop_event.is_set()
    assert not window.control.stop_event.is_set()


def test_cozy_worker_confirms_support_and_exits_after_scanning_house(tmp_path: Path, monkeypatch):
    from gametool.adapters import AdbFrameSource
    from gametool.vision import FrameNormalizer

    def capture(image):
        return cv2.imencode(".png", cv2.resize(image, (1080, 1920)))[1].tobytes()

    home = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_home.jpg")
    )
    assert home is not None
    home_screenshot = capture(home)
    support_panel = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step2.jpg")
    )
    assert support_panel is not None
    panel_screenshot = capture(support_panel)
    dialog = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step3.jpg")
    )
    assert dialog is not None
    dialog_screenshot = capture(dialog)
    house = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_house.jpg")
    )
    assert house is not None
    house = cv2.resize(house, (1080, 2400))
    house_screenshot = capture(house)
    zoomed_house = cv2.warpAffine(
        house, cv2.getRotationMatrix2D((540, 1200), 0, 0.88), (1080, 2400)
    )
    zoomed_screenshot = capture(zoomed_house)
    cleared_house = house.copy()
    cleared_house[1020:1150, 270:380] = 0
    cleared_house[1180:1310, 700:820] = 0
    cleared_house[2160:2280, 650:770] = 0
    cleared_screenshot = capture(cleared_house)
    growth_panel = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step5.jpg")
    )
    assert growth_panel is not None
    growth_screenshot = capture(growth_panel)
    supported_panel = cv2.imread(
        str(Path(__file__).resolve().parents[1] / "tests/fixtures/cozy_farm_step6.jpg")
    )
    assert supported_panel is not None
    supported_screenshot = capture(supported_panel)
    adbs = []
    zoomers = []

    class FakeZoom:
        def __init__(self, hwnd):
            self.count = 0
            zoomers.append(self)

        def zoom_out(self):
            self.count += 1

    class FakeAdb:
        def __init__(self, executable, serial):
            self.taps = []
            self.replacements = []
            self.swipes = []
            adbs.append(self)

        def display_density(self):
            return 480

        def device_state(self):
            return "device"

        def screencap(self):
            if not self.taps:
                return home_screenshot
            if len(self.taps) == 1:
                return panel_screenshot
            if len(self.taps) < 4:
                return dialog_screenshot
            if len(self.taps) == 5:
                return growth_screenshot
            if len(self.taps) == 6:
                return supported_screenshot
            if len(self.taps) == 7:
                return cleared_screenshot
            if len(self.taps) >= 8:
                return panel_screenshot
            return zoomed_screenshot if zoomers[0].count else house_screenshot

        def tap(self, x, y):
            self.taps.append((x, y))

        def replace_text(self, x, y, value):
            self.replacements.append((x, y, value))

        def swipe(self, x1, y1, x2, y2, duration_ms):
            self.swipes.append((x1, y1, x2, y2))

    monkeypatch.setattr("gametool.gui.AdbClient", FakeAdb)
    monkeypatch.setattr(
        "gametool.gui.AdbFrameSource",
        lambda adb: AdbFrameSource(adb, FrameNormalizer(height=1200, stretch_to_target=True)),
    )
    monkeypatch.setattr("gametool.gui.LdPlayerZoom", FakeZoom)
    monkeypatch.setattr(
        "gametool.gui.find_ldplayer_windows",
        lambda: [type("Window", (), {"hwnd": 42})()],
    )
    monkeypatch.setattr("gametool.gui.discover_ldplayer", lambda: (Path("adb"), "serial", "LD"))
    monkeypatch.setattr("gametool.gui.resource_root", lambda: Path(__file__).resolve().parents[1])
    monkeypatch.setattr("gametool.gui.data_root", lambda: tmp_path)
    window = GameToolWindow.__new__(GameToolWindow)
    window.messages = Queue()
    window.cozy_control = DesktopControl()
    window.cozy_uids = ("30623618",)
    window.cozy_min_growth_percent = 57

    window.run_cozy_worker()

    assert len(adbs) == 1
    assert len(adbs[0].taps) == 8
    assert zoomers[0].count == 3
    assert len(adbs[0].swipes) == 4
    assert len(adbs[0].replacements) == 1
    assert adbs[0].replacements[0][2] == "30623618"
    support_x, support_y = adbs[0].taps[0]
    search_x, search_y = adbs[0].taps[1]
    assert 880 <= support_x <= 1050
    assert 1616 <= support_y <= 1808
    assert 900 <= search_x <= 1080
    assert 624 <= search_y <= 784
    events = []
    while not window.messages.empty():
        events.append(window.messages.get_nowait())
    kinds = [event["event"] for event in events]
    assert "growth_support_confirmed" in kinds
    assert "house_scan_complete" in kinds
    assert "house_closed" in kinds
    assert "uid_list_complete" in kinds
    assert kinds[-2:] == ["session_end", "worker_done"]
    assert [event["screen"] for event in events if event["event"] == "click"] == [
        "init",
        "support_search",
        "uid_entry",
        "uid_search",
        "profile_support",
        "house_target",
    ]
    assert events[-2]["reason"] == "all_uids_processed"
