# CozyFarm Init Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a CozyFarm tab that detects and clicks Hỗ Trợ once from the supplied event home screen, then stops.

**Architecture:** Reuse the existing YAML flow, OpenCV template matcher, ADB capture/input, and safety gate. Route desktop runs by module, keeping one active worker; Adventure retains its current repeated-session behavior and CozyFarm runs one init session.

**Tech Stack:** Python 3.11+, Tkinter/ttk, OpenCV, Pydantic/YAML, pytest.

**Spec:** `docs/superpowers/specs/2026-11-19-cozy-farm-init-design.md`

## Global Constraints

- No new dependency; keep the current Tkinter and YAML conventions.
- Do not stage, commit, push, or rewrite Git history (AGENTS.md).
- Do not extract named constants except regex, date/time formats, or long messages (AGENTS.md).
- Do not add UID traversal or support ranking in this step.

## Review Focus

- A non-CozyFarm image or a support icon without its label must not produce an init click: tested in Task 1.
- A lower-right ROI on a 540×1200 normalized frame must locate the real button and map the tap inside it: tested in Task 1.
- A missing CozyFarm template must fail flow loading before a worker clicks: tested in Task 1.
- A 1080×2400 CozyFarm frame is accepted while Adventure still rejects it: tested in Task 2.
- Starting a second module while one worker is active must not create a second ADB worker: tested in Task 3.

---

### Task 1: CozyFarm init flow and image template

**Files:**
- Create: `config/cozy_farm.yaml`
- Create: `assets/cozy_farm/btn_support.png`
- Create: `tests/fixtures/cozy_farm_home.jpg` from the supplied screenshot, excluded from packaged assets
- Create: `tests/test_cozy_farm.py`

**Interfaces:**
- Consumes: `load_flow(path: Path, asset_root: Path)`, `compile_flow(...)`, `FrameNormalizer`, and `Runner.process(frame)`.
- Produces: a one-screen `cozy_farm` flow whose `init` click sets `Runner.finished` with `finished_reason == 'init'`.

- [x] **Step 1: Write failing tests** in `tests/test_cozy_farm.py`: load the flow; assert one `init` screen with `session_end`; normalize the real screenshot to 540×1200; assert the detector finds the button in the lower-right region and rejects a blank frame or an icon-only decoy; run the flow with a recording input and assert exactly one tap inside the found button and a finished session. Also assert loading fails if the template is absent.
- [x] **Step 2: Run** `rtk uv run --extra dev pytest -q tests/test_cozy_farm.py`; expected failure because the flow/template does not exist.
- [x] **Step 3: Create** the test fixture, crop the distinctive Hỗ Trợ button with its full label into `assets/cozy_farm/btn_support.png`, and write `config/cozy_farm.yaml` with `module: cozy_farm`, one `init` screen, a single template scale near 0.5, a tight lower-right ROI in 540×960 reference coordinates, `action: {type: click}`, and `session_end: true`. Use the image test to tune crop, threshold, and ROI; no whole-frame fallback during normal detection outside the ROI.
- [x] **Step 4: Run** the targeted test again; expected all tests in `tests/test_cozy_farm.py` pass. Inspect the crop visually.

### Task 2: Module-specific desktop resolution and one-shot execution

**Files:**
- Modify: `src/gametool/desktop.py`
- Modify: `tests/test_desktop.py`

**Interfaces:**
- Consumes: existing `run_session(...)`, `check_resolution(...)`, `DesktopControl`, and `AdbFrameSource`.
- Produces: `run_session(..., allowed_resolutions: tuple[tuple[int, int], ...] = ((1080, 1920),)) -> str`, preserving the Adventure default; CozyFarm caller passes `((1080, 1920), (1080, 2400))` and invokes it once.

- [x] **Step 1: Write failing tests**: default `run_session` rejects 1080×2400; explicit CozyFarm resolutions accept it; both reject other resolutions; `ready` reports the actual accepted resolution. Use a fake source/runner, not ADB.
- [x] **Step 2: Run** `rtk uv run --extra dev pytest -q tests/test_desktop.py`; expected targeted failures for the new parameter/behavior.
- [x] **Step 3: Add** optional resolution policy to `run_session` and its checks while retaining the current default error behavior and 480 DPI check. Keep the one-shot decision in the GUI caller, not in Adventure's repeated-session function.
- [x] **Step 4: Run** the targeted desktop tests; expected pass.

### Task 3: Two module tabs and exclusive workers

**Files:**
- Modify: `src/gametool/gui.py`
- Modify: `tests/test_gui.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: CozyFarm flow from Task 1 and `run_session(..., allowed_resolutions=...)` from Task 2.
- Produces: a `ttk.Notebook` with Adventure and CozyFarm tabs; CozyFarm Start/Stop, status, log; shared update controls; one active worker. CozyFarm runs its flow once and reports the init click without Adventure-specific session text.

- [x] **Step 1: Write failing GUI tests** for two tab labels, CozyFarm Start when idle, rejection of a second start while a worker is live, CozyFarm stop, and CozyFarm `session_end` status/log. Use fake Tk widgets or a display-capable Tk harness as appropriate; assert visible behavior, not source text.
- [x] **Step 2: Run** `rtk uv run --extra dev pytest -q tests/test_gui.py`; expected failures for absent tabs and CozyFarm controls.
- [x] **Step 3: Move** Adventure's current controls/log into its tab, add the CozyFarm tab, route event/status/log handling by active module, and add a single-run CozyFarm worker using the shared discovery, capture, flow compiler, and click gate. Disable both Start buttons during a run and restore them on worker completion. Keep shared updater outside the notebook and its mandatory block effective for both modules. Document the phase-one behavior and screenshot-layout limit in `README.md`.
- [x] **Step 4: Run** the targeted GUI tests; expected pass.

### Task 4: Full verification and review

**Files:** all changed files above.

- [x] **Step 1: Run** `rtk uv run --extra dev pytest -q`; record total passed/failed.
- [x] **Step 2: Run** `rtk uv run --extra dev ruff check src tests` and `rtk uv run --extra dev ruff format --check src tests`; expected zero errors.
- [x] **Step 3: Run** `rtk uv run --extra dev mypy --strict src/gametool`; expected zero errors.
- [x] **Step 4: Review** `rtk git diff` and `rtk git status --short`, verify the supplied screenshot fixture is test-only, and leave the tree uncommitted.

## Self-review

All design requirements map to Tasks 1–3. Task 1 validates the actual screenshot and stopping behavior; Task 2 covers its taller frame without loosening Adventure; Task 3 covers tab ownership and exclusive workers. The remaining live risk is how CozyFarm renders in a 1080×1920 LDPlayer capture, which requires a real capture for calibration.
