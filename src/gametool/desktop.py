from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2

from gametool.core import Frame, InputController, Point
from gametool.engine import Runner


@dataclass(frozen=True)
class LdWindow:
    hwnd: int
    title: str
    pid: int
    executable: Path


@dataclass(frozen=True)
class LdInstance:
    index: int
    title: str
    hwnd: int
    pid: int


class StopRequested(RuntimeError):
    pass


class StopAwareInput:
    def __init__(self, inner: InputController, stopped: threading.Event):
        self.inner, self.stopped = inner, stopped

    def tap(self, point: Point) -> None:
        if self.stopped.is_set():
            raise StopRequested("Stop requested before tap")
        self.inner.tap(point)

    def swipe(self, start: Point, end: Point, duration_ms: int) -> None:
        if self.stopped.is_set():
            raise StopRequested("Stop requested before swipe")
        self.inner.swipe(start, end, duration_ms)


def is_ldplayer_process(executable: Path) -> bool:
    return executable.name.lower() in {
        "dnplayer.exe",
        "ldplayer.exe",
        "ldplayer9.exe",
        "ldplayer14.exe",
    }


def parse_adb_devices(output: str) -> list[str]:
    return [
        fields[0]
        for line in output.splitlines()
        if len(fields := line.split()) >= 2 and fields[1] == "device"
    ]


def parse_ldconsole_list2(output: str) -> list[LdInstance]:
    instances = []
    for line in output.splitlines():
        fields = line.strip().split(",")
        if len(fields) < 6 or fields[4] != "1":
            continue
        try:
            instances.append(LdInstance(int(fields[0]), fields[1], int(fields[2]), int(fields[5])))
        except ValueError:
            continue
    return instances


def select_ldplayer_serial(
    windows: list[LdWindow], devices: list[str], instances: list[LdInstance]
) -> str:
    if len(windows) != 1:
        raise ValueError(f"Expected one running LDPlayer window, found {len(windows)}")
    window = windows[0]
    matches = [item for item in instances if item.hwnd == window.hwnd or item.pid == window.pid]
    if len(matches) != 1:
        raise ValueError("Could not identify the LDPlayer instance from ldconsole list2")
    index = matches[0].index
    for serial in (f"emulator-{5554 + 2 * index}", f"127.0.0.1:{5555 + 2 * index}"):
        if serial in devices:
            return serial
    raise ValueError("LDPlayer ADB device is not connected")


def find_ldplayer_windows() -> list[LdWindow]:
    if sys.platform != "win32":
        raise RuntimeError("LDPlayer discovery requires Windows")
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    found: dict[int, LdWindow] = {}

    def visit(hwnd: int, _parameter: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        title_buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(0x1000, False, pid.value)
        if not process:
            return True
        try:
            path_buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(path_buffer))
            if not kernel32.QueryFullProcessImageNameW(process, 0, path_buffer, ctypes.byref(size)):
                return True
            executable = Path(path_buffer.value)
        finally:
            kernel32.CloseHandle(process)
        if is_ldplayer_process(executable):
            found[pid.value] = LdWindow(hwnd, title_buffer.value, pid.value, executable)
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return list(found.values())


def resource_root() -> Path:
    frozen_root = getattr(sys, "_MEIPASS", None)
    return Path(frozen_root) if frozen_root else Path(__file__).resolve().parents[2]


def data_root() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "GameTool"


def clear_output(output: Path) -> None:
    if output.exists():
        shutil.rmtree(output)


def find_adb() -> Path:
    candidates = [
        resource_root() / "adb.exe",
        Path(sys.executable).resolve().parent / "adb.exe",
    ]
    configured = os.environ.get("ADB_PATH")
    if configured:
        candidates.append(Path(configured))
    discovered = shutil.which("adb")
    if discovered:
        candidates.append(Path(discovered))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("adb.exe not found in the bundle or ADB_PATH")


def discover_ldplayer() -> tuple[Path, str, str]:
    windows = find_ldplayer_windows()
    if len(windows) != 1:
        raise ValueError(f"Expected one running LDPlayer window, found {len(windows)}")
    window = windows[0]
    console = next(
        (
            path
            for directory in (window.executable.parent, window.executable.parent.parent)
            for name in ("ldconsole.exe", "dnconsole.exe")
            if (path := directory / name).is_file()
        ),
        None,
    )
    if console is None:
        raise FileNotFoundError("ldconsole.exe or dnconsole.exe not found beside LDPlayer")
    adb = find_adb()
    listed = subprocess.run(
        [str(console), "list2"],
        cwd=console.parent,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=10,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if listed.returncode:
        raise RuntimeError(listed.stderr.strip() or "ldconsole list2 failed")
    devices = subprocess.run(
        [str(adb), "devices"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=10,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if devices.returncode:
        raise RuntimeError(devices.stderr.strip() or "adb devices failed")
    serial = select_ldplayer_serial(
        windows, parse_adb_devices(devices.stdout), parse_ldconsole_list2(listed.stdout)
    )
    return adb, serial, window.title


def check_resolution(width: int, height: int) -> None:
    if (width, height) != (1080, 1920):
        raise ValueError(f"LDPlayer must be 1080x1920; actual framebuffer is {width}x{height}")


def check_density(density: int) -> None:
    if density != 480:
        raise ValueError(f"LDPlayer must be 480 DPI; actual Android density is {density} DPI")


class DesktopControl:
    def __init__(self, timeout_ms: int = 5000, stop_event: threading.Event | None = None):
        self.timeout_ms = timeout_ms
        self.stop_event = stop_event or threading.Event()
        self._runner: Runner | None = None
        self._lock = threading.Lock()

    def apply_timeout_ms(self, value: str) -> int:
        try:
            parsed = int(value.strip())
        except ValueError as error:
            raise ValueError("Click timeout must be an integer in ms") from error
        if not 100 <= parsed <= 120000:
            raise ValueError("Click timeout must be between 100 and 120000 ms")
        with self._lock:
            self.timeout_ms = parsed
            if self._runner is not None:
                self._runner.change_timeout_s = parsed / 1000
        return parsed

    def attach(self, runner: Runner) -> None:
        with self._lock:
            self._runner = runner
            runner.change_timeout_s = self.timeout_ms / 1000

    def detach(self) -> None:
        with self._lock:
            self._runner = None


def load_timeout(path: Path) -> int:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))["click_timeout_ms"]
        control = DesktopControl()
        return control.apply_timeout_ms(str(value))
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return 5000


def save_timeout(path: Path, timeout_ms: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"click_timeout_ms": timeout_ms}), encoding="utf-8")
    temporary.replace(path)


class DesktopSource(Protocol):
    raw_width: int
    raw_height: int

    def start(self) -> None: ...

    def latest(self) -> Frame | None: ...

    def stop(self) -> None: ...


def run_session(
    source: DesktopSource,
    make_runner: Callable[[], Runner],
    control: DesktopControl,
    emit: Callable[[dict[str, Any]], None],
    output: Path,
    density: int,
) -> str:
    source.start()
    try:
        frame = source.latest()
        if control.stop_event.is_set():
            emit({"event": "stopped"})
            return "stopped"
        if frame is None:
            raise RuntimeError("LDPlayer did not return a frame")
        check_resolution(source.raw_width, source.raw_height)
        check_density(density)
        runner = make_runner()
        control.attach(runner)
        emit(
            {
                "event": "ready",
                "resolution": "1080x1920",
                "density": density,
                "timeout_ms": control.timeout_ms,
            }
        )
        output.mkdir(parents=True, exist_ok=True)
        with (output / "events.jsonl").open("a", encoding="utf-8") as log:
            while not control.stop_event.is_set():
                try:
                    runner.process(frame)
                except StopRequested:
                    emit({"event": "stopped"})
                    return "stopped"
                while runner.events:
                    event = runner.events.pop(0)
                    log.write(json.dumps(event, ensure_ascii=False) + "\n")
                    log.flush()
                    emit(event)
                if runner.paused_reason:
                    screenshot = output / time.strftime("paused_%Y%m%d_%H%M%S.png")
                    cv2.imwrite(str(screenshot), frame.image)
                    emit(
                        {"event": "pause", "reason": runner.paused_reason, "frame": str(screenshot)}
                    )
                    return "paused"
                if runner.finished:
                    emit({"event": "session_end"})
                    return "finished"
                frame = source.latest()
                if control.stop_event.is_set():
                    break
                if frame is None:
                    raise RuntimeError("LDPlayer frame capture stopped")
                check_resolution(source.raw_width, source.raw_height)
        emit({"event": "stopped"})
        return "stopped"
    finally:
        control.detach()
        source.stop()
