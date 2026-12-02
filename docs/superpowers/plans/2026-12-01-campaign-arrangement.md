# Campaign Arrangement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After all 15 recommended Tatari are selected, move them to the saved 5×5 formation with a minimum number of direct drag-and-swap actions.

**Architecture:** Build a pure swap planner from a verified current map and target map. A guarded runner scans the board once, executes the precomputed drags, verifies the first occupied swap, and captures once at the end to validate all targets. CLI and GUI call it only after deployment reports completion.

**Tech Stack:** Python, OpenCV, existing `CampaignRuntime`, `InputController`, and `FrameSource`.

**Spec:** `docs/superpowers/specs/2026-12-01-campaign-arrangement-design.md`

## Global Constraints

- Keep the existing working tree; do not stage or commit (repository `AGENTS.md`).
- Prefix every shell command with `rtk` (repository `AGENTS.md`).
- Reuse loaded catalog, formation and board templates; no per-move asset reload.
- Do not drag until 15/15 and all 15 recommended identities are confidently located.
- Capture after the first drag and at the end, not after each drag.

## Review Focus

- A name missing, duplicated, or ambiguous in the initial board scan must produce no drag.
- An occupied-target swap must update both unit positions in the predicted map.
- A source whose target is empty must free its old cell and take the target cell.
- The first drag's count or both-cell identity mismatch must stop further drags.
- A final mismatch must report the unresolved cells without corrective drags.

---

### Task 1: Minimum swap planner

**Files:** Create `src/gametool/campaign_arrange.py`; test in `tests/test_campaign_arrange.py`.

**Interface:** `plan_swaps(current: dict[tuple[int, int], str], targets: dict[str, tuple[int, int]]) -> tuple[CampaignSwap, ...]`; each `CampaignSwap` records the dragged name, source, target, and displaced name or `None`.

- [x] Write tests for an empty-target chain, an occupied cycle, an already correct board, duplicate or missing names, and all small permutations compared with breadth-first search minimum distances.
- [x] Run focused tests and observe the expected failure.
- [x] Implement the deterministic planner, updating both sides of each predicted swap.
- [x] Run focused tests (4 passed) and compare every expected result.

### Task 2: Guarded drag runner

**Files:** Extend `src/gametool/campaign_arrange.py`; test in `tests/test_campaign_arrange.py`.

**Interface:** `arrange_formation(frame, lookup, source, controller, board, count_reader, *, should_stop=...) -> ArrangementOutcome`.

- [x] Write tests that reject count 12/15 or uncertain board identity without input, confirm an occupied first swap before the next drag, use only first and final captures, and stop without correction when final verification fails.
- [x] Run focused tests and observe the expected failure.
- [x] Implement board-map validation, drag execution, predicted map updates, first-swap verification, and final verification using existing board templates.
- [x] Run focused and campaign tests; compare every expected result.

### Task 3: CLI and GUI integration

**Files:** Modify `src/gametool/cli.py`, `src/gametool/gui.py`, `README.md`; test in `tests/test_campaign_arrange.py` and `tests/test_gui.py`.

- [x] Write tests that arrangement is called only after selection is complete, and that its result is surfaced in CLI and GUI reports.
- [x] Run focused tests and observe the expected failure.
- [x] Connect the guarded runner using the existing runtime, source and controller. Save final frame and unresolved reason.
- [x] Run `rtk .venv/bin/ruff check`, `rtk .venv/bin/pytest -q`, and `rtk git diff --check` (349 tests passed).

## Execution note

The user already approved direct drag-and-swap execution in this chat. The current repository has uncommitted campaign work, so this plan runs in place without creating a worktree or making commits. The movement runner will not operate on the current 12/15 AVD state.
