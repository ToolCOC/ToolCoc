# CozyFarm Growth Decision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read Tatari growth speed, apply a saved inclusive threshold, and support an eligible Tatari while continuing past lower values.

**Architecture:** Add a CozyFarm panel reader and decision runner around the existing shared `HouseScanRunner`. Add a saved threshold to CozyFarm settings and the desktop tab. Keep all input gated and vision-based.

**Tech Stack:** Python, Tkinter, OpenCV, pytest.

**Spec:** `docs/superpowers/specs/2026-11-20-cozy-farm-growth-decision-design.md`

## Global Constraints

- Default threshold is 220%; equality qualifies.
- OCR failure must not trigger a support tap.
- The shared house scanner and Like detector must remain reusable by other modules.
- Never revisit a rejected Tatari in the same house; cap the scan.
- Do not stage or commit Git changes.

## Review Focus

- `57%` on the supplied panel is parsed exactly and rejected at 220%.
- `220%` qualifies, while `219%` does not.
- Unknown glyphs and absent panel controls pause without support taps.
- A rejected badge is not tapped again when the panel closes or camera pans.
- Restart loads the saved threshold and detects unsaved edits.

---

### Task 1: Panel recognition and percentage OCR

**Files:** `assets/cozy_farm/`, `src/gametool/cozy_farm_vision.py`, `tests/fixtures/cozy_farm_step5.jpg`, `tests/test_cozy_farm_growth.py`

- [ ] Write fixture tests for the panel, 57% and support button; confirm RED.
- [ ] Add glyph and control crops with a reader that reports an integer or rejects the frame; confirm GREEN.
- [ ] Test synthetic 219%, 220% and unreadable percentages; confirm GREEN.

### Task 2: Saved threshold and desktop control

**Files:** `src/gametool/cozy_farm.py`, `src/gametool/gui.py`, `tests/test_cozy_farm_settings.py`, `tests/test_gui.py`

- [ ] Write failing tests for default, save/reload, invalid values and unsaved edits; confirm RED.
- [ ] Add one threshold field and persist it with CozyFarm UID settings; confirm GREEN.

### Task 3: Decision flow and retry in house

**Files:** `src/gametool/cozy_farm_growth.py`, `src/gametool/house.py`, `src/gametool/gui.py`, `tests/test_cozy_farm_growth.py`, `README.md`

- [ ] Write failing tests for inclusive support, below-threshold close and rescan, duplicate avoidance, and OCR failure; confirm RED.
- [ ] Implement the CozyFarm continuation and GUI events; confirm GREEN.
- [ ] Run all tests, Ruff, mypy for default and win32, package tests, and `git diff --check`; inspect status without staging.
