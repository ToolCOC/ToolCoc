# Campaign Direct Deployment Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans in this session. Steps use checkbox syntax for tracking.

**Goal:** Replace GUI board scanning and separate arranging with one initial recall-all/direct deployment, then rebuild only after defeat when the proposed formation changes.

**Architecture:** The GUI tracks the successfully deployed formation signature for the current session. A focused deployment routine recalls all and drags identified roster cards to formation coordinates, confirming count before battle. Battle polling and retry handling remain in the existing worker.

**Tech Stack:** Python, OpenCV, pytest, Tkinter GUI, ADB/Windows input controllers.

**Spec:** `docs/superpowers/specs/2026-12-04-campaign-direct-deploy-design.md`

## Global Constraints

- Do not stage, commit, amend, push, or rewrite Git history.
- Keep the battle polling interval and retry limit unchanged.
- Do not add named constants except regex, date/time formats, and long messages.
- Before reporting completion, run `rtk bun run test`, `rtk bun run lint`, and `rtk bun run typecheck` successfully.

## Review Focus

- A recall-all click that fails must not lead to placement over an occupied board.
- A missed drag must not silently mark a Tatari as placed.
- A roster card match must resolve to the intended family before dragging.
- A stopped worker must not start battle after partial deployment.
- A changed stage with an identical formation must reuse the team after defeat.

---

### Task 1: Formation identity

**Files:** Create `src/gametool/campaign_direct_deploy.py`; test `tests/test_campaign_direct_deploy.py`.

- [x] Write a failing test showing formations with the same family at the same cells have the same identity across stages, while a changed cell differs.
- [x] Run the focused test and confirm its expected failure.
- [x] Implement the formation signature used for session tracking.
- [x] Run the focused test and confirm it passes.

### Task 2: Recall-all and direct drag

**Files:** Modify `src/gametool/campaign_direct_deploy.py`, `src/gametool/windows.py`, and `src/gametool/core.py` only if needed for drag support; test `tests/test_campaign_direct_deploy.py`.

- [x] Write failing tests for recall-all, element filtering, roster-to-target drag, missed drag, and stop behavior.
- [x] Run focused tests and confirm expected failures.
- [x] Implement direct deployment using existing roster recognition and count reader.
- [x] Run focused tests and confirm they pass.

### Task 3: GUI integration and regression coverage

**Files:** Modify `src/gametool/gui.py` and `tests/test_gui.py`.

- [x] Write failing GUI tests for the chapter-map `Chiến Đấu` button, first deployment, same and changed formation after defeat, initial failure, and unchanged battle polling.
- [x] Run focused tests and confirm expected failures.
- [x] Connect direct deployment to GUI, replace obsolete GUI scan/deploy/arrange tests, and keep event reporting accurate.
- [x] Run focused tests and the required repository checks; review `git diff` and `git status` without committing.
