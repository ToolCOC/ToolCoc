# GameTool Windows Desktop Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Leave the working tree uncommitted.

**Goal:** Ship a Windows GUI executable that automatically runs the existing game flow in a 1080×1920, 480 DPI LDPlayer instance.

**Architecture:** A discovery and session module owns LDPlayer/ADB selection, resolution validation, stop handling, and runner events. A Tkinter module renders state and drains worker events. The Bun packaging script builds a windowed PyInstaller executable with assets and ADB.

**Tech Stack:** Python 3.11, Tkinter, OpenCV, ADB, PyInstaller, Bun.

**Spec:** `docs/superpowers/specs/2026-11-14-windows-desktop-design.md`

## Global Constraints

- Click timeout is the post-click screen-change wait in milliseconds.
- The framebuffer must be exactly 1080×1920 with Android density 480 DPI before any click.
- GUI callbacks must not block the Tkinter event loop.
- Do not stage or commit.

## Review Focus

- No LDPlayer or ADB device: show a clear error and send no click.
- Multiple device/instance ambiguity: do not select another emulator silently.
- Wrong framebuffer size: stop before creating the runner.
- Stop during a slow ADB capture: exit after the capture, with no subsequent click.
- Apply during a running session: update the runner timeout without restarting it.

### Task 1: LDPlayer discovery and resolution guard

**Files:** `src/gametool/desktop.py`, `tests/test_desktop.py`

- [x] Add failing tests for unique selection, ambiguity, and wrong-resolution rejection.
- [x] Implement ADB and LDPlayer discovery with the running instance's ADB serial.
- [x] Validate the first captured framebuffer before processing it.
- [x] Run targeted tests and full suite.

### Task 2: Stoppable runner and settings

**Files:** `src/gametool/desktop.py`, `tests/test_desktop.py`

- [x] Add failing tests for Stop, session end, and timeout Apply during a run.
- [x] Implement worker-safe event reporting and timeout updates.
- [x] Persist timeout in local application data and load it on startup.
- [x] Run targeted tests and full suite.

### Task 3: Windows modal GUI and package

**Files:** `src/gametool/gui.py`, `scripts/package-win.ts`, `package.json`, `README.md`, `tests/test_desktop.py`

- [x] Add tests for build arguments and resource paths where behavior can be checked without Windows.
- [x] Build Tkinter window with status, log table, Start, Stop, timeout field, and Apply.
- [x] Configure a windowed executable build with templates, configuration, and ADB.
- [x] Run tests, lint, typecheck, format check, Bun packaging syntax check, and a macOS smoke import.
- [x] Document the Windows build and launch commands.
- [ ] Run PyInstaller and launch `GameTool.exe` on Windows.
