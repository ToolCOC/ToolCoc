# CozyFarm UTC Schedule Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a saved, disabled-by-default CozyFarm daily schedule at 00:00 and 07:00 UTC.

**Architecture:** Extend CozyFarm settings and the desktop tab, then check due slots from the existing Tk poll loop. Atomically claim each UTC date and time on disk to avoid duplicate starts across restarts or app instances, and reuse the current CozyFarm worker guard.

**Tech Stack:** Python, Tkinter, pytest.

**Spec:** `docs/superpowers/specs/2026-11-20-cozy-farm-utc-schedule-design.md`

## Global Constraints

- Schedule only while the app is open.
- Default times 00:00 and 07:00 UTC; disabled by default.
- A slot launches at most once per UTC date, without overlapping an active worker.
- Do not stage or commit.

## Review Focus

- Local timezone changes do not affect UTC matching.
- Repeated 100 ms Tk polls do not launch repeatedly.
- Restarting during a scheduled minute does not relaunch that slot.
- Two app instances or a backward clock jump do not relaunch a claimed slot.
- An active Adventure or CozyFarm worker blocks scheduled start.
- Unsaved UI edits do not silently become the scheduled configuration.

---

### Task 1: Schedule settings

**Files:** `src/gametool/cozy_farm.py`, `tests/test_cozy_farm_settings.py`

- [ ] Add failing tests for defaults, valid/invalid UTC times, save/reload and old settings migration.
- [ ] Implement parsing and atomic settings persistence; confirm tests pass.

### Task 2: Desktop controls and scheduling

**Files:** `src/gametool/gui.py`, `tests/test_gui.py`, `README.md`

- [ ] Add failing GUI and scheduler tests for disabled, due, duplicate, restart and busy worker behavior.
- [ ] Add checkbox, time input, save/start validation and scheduled run dispatch; confirm tests pass.
- [ ] Run full Python tests, Ruff, mypy default/win32, package tests and diff checks.
