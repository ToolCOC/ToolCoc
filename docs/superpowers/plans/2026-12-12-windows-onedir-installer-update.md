# Windows Onedir Installer and Remote Update Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the Windows GUI as onedir, install it per user, and update it remotely through a verified silent installer while preserving user data.

**Architecture:** A PyInstaller spec produces `dist/GameTool/`; Inno Setup compiles a public first-install setup and a guarded update-only installer from that tree. The signed update manifest points only to the update-only installer on R2, and the GUI launches it after verifying the download. All mutable data lives under `%APPDATA%\GameTool` on Windows.

**Tech Stack:** Python, PyInstaller, Inno Setup 6, Bun/TypeScript, GitHub Actions, pytest.

**Spec:** `docs/superpowers/specs/2026-12-12-windows-onedir-installer-update-design.md`

## Global Constraints

- Preserve already staged and unrelated working-tree changes; do not stage, commit, or push.
- Keep signed manifest schema 1 and SHA256 verification.
- The R2 updater installer must require an existing per-user installation and `/VERYSILENT /UPDATE=1`; reopen the app only after a successful installation.
- User configuration, logs, mutable assets, and update downloads must not be written to the install directory.
- No backward compatibility with the onefile updater or its data layout is required.

## Review Focus

- A Windows app with both `APPDATA` and `LOCALAPPDATA` set must write under roaming AppData; add a path test in Task 3.
- The update-only installer must refuse first installation; inspect its registry and launch-parameter guards in Task 1.
- A failed installer launch must leave the current app running and report an error; add a launch test in Task 2.
- A downloaded file with the wrong SHA256 must never be launched; keep or add a service test in Task 2.
- Silent installs without `/UPDATE=1` must not unexpectedly launch GameTool; review the Inno `[Run]` condition in Task 1.

---

### Task 1: Build and installer tree

**Files:** Create `scripts/GameTool.spec`; modify `scripts/package-win.ts`, `scripts/package-setup.ts`, `scripts/game-tool.iss`, `scripts/package-win.test.ts`, `scripts/package-setup.test.ts`.

**Interfaces:** `pyinstallerArgs(root: string, adb: string): string[]` returns the spec invocation; `innoArgs(root, compiler, version, updateOnly=false)` selects the installer variant. Outputs are `dist/GameTool/GameTool.exe`, `dist/GameToolSetup.exe`, and `dist/GameToolUpdate.exe`.

- [x] Change packaging tests to require the spec path and onedir output, and run `rtk bun run test:package` to see the expected failure.
- [x] Add the spec with `COLLECT`; switch the Bun build script to it and check the new output path.
- [x] Change Inno `[Files]` to recursively copy the onedir tree and update the setup preflight path. Keep per-user path, shortcuts, and uninstall registration.
- [x] Guard the update-only build with `InitializeSetup` checking `/UPDATE=1` and the HKCU uninstall registration; add an updater-only silent launch condition in `[Run]` and review both against Inno Setup documentation.
- [x] Run `rtk bun run test:package` and `rtk bun run package:check`.

### Task 2: Installer-based remote update and release artifact

**Files:** Replace `src/gametool/updater/windows_exe.py` with `src/gametool/updater/windows_installer.py`; modify `src/gametool/gui.py`, `src/gametool/updater/service.py`, `tools/release.py`, `scripts/release-win.ts`, `.github/workflows/build-windows-setup.yml`, `.github/workflows/deploy-update.yml`, `tests/test_updater_windows.py`, `tests/test_updater.py`, `scripts/release-win.test.ts`.

**Interfaces:** `WindowsInstaller.apply(setup: Path) -> None` starts the downloaded installer asynchronously and raises on launch failure; `UpdateService.download_release("app", root)` saves `updates/GameToolUpdate.exe` only after signed-manifest, size, and SHA256 checks.

- [x] Write and run failing tests for installer launch flags and app artifact naming.
- [x] Implement installer launch, replace GUI call site, and remove onefile replacement and rollback hooks.
- [x] Update release script, release test, and workflows to put both installers in GitHub Release, but publish only `GameToolUpdate.exe` to R2 as the app artifact.
- [x] Run targeted Python and Bun package tests; inspect generated workflow commands and release manifest URLs.

### Task 3: Roaming user data and documentation

**Files:** Modify `src/gametool/desktop.py`, `tests/test_desktop.py`, `README.md`.

**Interfaces:** `data_root() -> Path` returns `%APPDATA%\GameTool` on Windows.

- [x] Write and run a failing Windows data-root test.
- [x] Implement the Windows data root; update the README paths and install/update instructions.
- [x] Run targeted Python tests.

### Task 4: Final verification and rollout handoff

**Files:** Review every file changed in Tasks 1–3 and the spec.

- [x] Check each original requirement against the code and installer definition; confirm the R2 package cannot be used for a fresh install.
- [x] Run `rtk bun run test`, `rtk bun run lint`, and `rtk bun run typecheck` locally; report exact exit codes.
- [x] Run `rtk git status --short` and `rtk git diff --check`; leave the tree uncommitted.
- [ ] After user-controlled commit/push, use the existing Windows workflow to build the installer; do not claim a Windows build passed until its artifact exists.
