# CozyFarm House Scan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Confirm a CozyFarm house visit, zoom out fully, sweep left and right to the camera limits, and tap a Tatari's plant badge.

**Architecture:** Continue the compiled CozyFarm flow inside a reusable `HouseScanRunner` that accepts visit and target detectors. Reuse ADB for pan and tap, add a gated Windows F5 zoom action, and estimate camera motion from screenshots to bound the sweep. Keep the Like anchor in the common house module and the plant target in `cozy_farm_vision.py`.

**Tech Stack:** Python 3.11+, Tkinter, OpenCV, ADB, ctypes Win32, pytest.

**Spec:** `docs/superpowers/specs/2026-11-20-cozy-farm-house-scan-design.md`

## Global Constraints

- Preserve the current first-three-step flow and desktop tabs.
- Tap the plant badge itself; never tap the Like button.
- Scan both horizontal limits even when each house has a different width.
- Reuse the one-second action gate and Stop event.
- Do not stage or commit Git changes.

## Review Focus

- The Like button appears on a non-house view: stage gating must prevent early zoom.
- F5 is not delivered: zoom verification must pause after bounded attempts.
- A house has no plant badge: scan both edges, then pause with a frame.
- Animated sprites move while the camera does not: background feature matching must still recognize the boundary.
- A badge appears near the fixed footer: never tap outside the playfield.
- Several Tatari badges appear at once: tap one badge only, then finish the session.

---

### Task 1: Visual anchors

**Files:** `assets/common/btn_like.png`, `assets/cozy_farm/icon_plant.png`, `src/gametool/house.py`, `src/gametool/cozy_farm_vision.py`, `tests/fixtures/cozy_farm_house.jpg`, `tests/test_cozy_farm_house.py`

**Interfaces:** Two `TemplateDetector` instances consume normalized house frames.

- [ ] Add a failing fixture test: Like is found on the house frame but not prior CozyFarm screens; plant badge is found at three independent locations and not in blank frames.
- [ ] Run the test and confirm RED.
- [ ] Add exact crops from `1.jpg` and detector configuration.
- [ ] Run the test and confirm GREEN.

### Task 2: Gated zoom control and camera motion

**Files:** `src/gametool/adapters.py`, `src/gametool/core.py`, `src/gametool/desktop.py`, `src/gametool/engine.py`, `src/gametool/house.py`, associated tests.

**Interfaces:** `zoom_out()` through `AdbInput`/`StopAwareInput`/`GatedInput`; `camera_transform(before, after)` returns map scale and horizontal motion when enough features match.

- [ ] Add failing tests for gated/stop-aware zoom and Win32 host F5 delivery.
- [ ] Run and confirm RED; implement the minimal input path; confirm GREEN.
- [ ] Add failing synthetic-frame tests for shrinking scale, horizontal camera movement, and unchanged map with a small animated region.
- [ ] Run and confirm RED; implement a bounded OpenCV transform estimator; confirm GREEN.

### Task 3: House scanner and desktop integration

**Files:** `src/gametool/house.py`, `src/gametool/cozy_farm_vision.py`, `src/gametool/gui.py`, `tests/test_cozy_farm_house.py`, `tests/test_gui.py`, `README.md`.

**Interfaces:** `HouseScanRunner` continues after `profile_support`; it recognizes Like, zooms to a stable minimum, scans toward one edge and then the other, taps the first playfield plant badge, and ends with `house_target_selected`.

- [ ] Add failing tests for the full sequence, absent badge at both edges, zoom failure, and Stop during zoom/pan.
- [ ] Run and confirm RED; implement the scanner and GUI wiring; confirm GREEN.
- [ ] Update user instructions for step 4.
- [ ] Run all Python and package tests, Ruff, mypy (default and win32), and `git diff --check`; inspect `git status` without staging or committing.
