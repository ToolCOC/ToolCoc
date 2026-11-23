# CozyFarm Full UID Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Confirm support, finish scanning each house, return to step 2, and process every configured UID once.

**Architecture:** Add vision anchors for the supported status and shared X. Extend the CozyFarm runner with confirmation and UID loop phases, reusing the shared house scan and existing ADB text replacement.

**Tech Stack:** Python, OpenCV, Tkinter, ADB, pytest.

**Spec:** `docs/superpowers/specs/2026-11-20-cozy-farm-full-uid-loop-design.md`

## Global Constraints

- One pass through saved UID list, then stop on step 2.
- Never advance after an unconfirmed support, panel close, house exit, or step-2 return.
- Common X template and detector must remain reusable.
- Do not stage or commit Git changes.

## Review Focus

- Step-6 status template matches `3.jpg` but not the pre-support panel.
- Several successful supports in one house do not finish early or repeat a Tatari.
- A house with no marked Tatari exits after both edges.
- UID text replacement clears the prior UID before entering the next.
- Final UID ends once after returning to step 2.

---

### Task 1: Visual anchors

**Files:** `assets/common/btn_close.png`, `assets/common/btn_close_mask.png`, `assets/cozy_farm/status_supported.png`, `assets/cozy_farm/status_supported_mask.png`, `src/gametool/common_vision.py`, `src/gametool/cozy_farm_vision.py`, `tests/fixtures/cozy_farm_step6.jpg`.

- [x] Write and run failing fixture tests for common X and supported status.
- [x] Add tight crops and reusable detectors; confirm tests pass.

### Task 2: House completion and support confirmation

**Files:** `src/gametool/house.py`, `src/gametool/cozy_farm_growth.py`, `tests/test_cozy_farm_growth.py`.

- [x] Write failing tests for support confirmation, retry scan, no-target house exit, and timeout pauses.
- [x] Implement the phase transitions and default scan-exhausted hook; confirm tests pass.

### Task 3: UID advancement and desktop integration

**Files:** `src/gametool/cozy_farm_growth.py`, `src/gametool/gui.py`, `src/gametool/adapters.py`, `tests/test_gui.py`, `tests/test_config_adapters.py`, `README.md`.

- [x] Write failing tests for first and second UID, explicit text clearing, final completion, and GUI progress.
- [x] Pass all UIDs into the runner, reset per-house state after step 2, and update logs; confirm tests pass.
- [x] Run full Python tests, Ruff, mypy default/win32, package tests and `git diff --check`.
