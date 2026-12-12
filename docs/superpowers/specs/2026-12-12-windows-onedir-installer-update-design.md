# Windows onedir installer and remote update design

## Intent

Ship GameTool for Windows as a PyInstaller directory inside a per-user Inno Setup installer. Keep settings, logs, downloaded updates, and mutable assets outside the install directory. Use the installer itself for remote application updates.

## Current state

| Requirement | Current behavior | Status |
| --- | --- | --- |
| PyInstaller `onedir`, windowed, icon, spec with `COLLECT` | `scripts/package-win.ts` invokes `--onefile --windowed --icon`; no spec | Missing |
| Installer packages `dist/` directory | Inno Setup copies only `dist/GameTool.exe` | Missing |
| Per-user install, shortcuts, uninstall | Inno Setup uses `{localappdata}\Programs\GameTool`, `PrivilegesRequired=lowest`, Start Menu icon, optional desktop icon, and Inno uninstaller | Present |
| Startup version check without blocking UI | GUI schedules `check_updates(False)` and runs `UpdateService.check` in a daemon thread | Present |
| Notify, download, SHA256 | Signed `version.json` is checked; prompt, background download, size and SHA256 verification exist | Present for old EXE artifact |
| Install, exit, reopen | `WindowsExeInstaller` replaces only `GameTool.exe` and starts it | Incompatible with `onedir` |
| User data in `%APPDATA%` | `data_root()` uses `%LOCALAPPDATA%\GameTool` | Missing |
| Windows pipeline | Workflow builds installer but publishes raw EXE for the signed update manifest | Needs change |

## Chosen design

1. Build `scripts/GameTool.spec` with `Analysis`, windowed `EXE(exclude_binaries=True, icon=...)`, and `COLLECT` named `GameTool`. Include project assets, configuration, ADB binaries, OpenCV, Windows capture, certifi, and package metadata. `bun run package:win` calls PyInstaller with the spec and checks `dist/GameTool/GameTool.exe`.
2. Inno Setup copies `dist/GameTool/*` recursively into `{localappdata}\Programs\GameTool`. The same script compiles `GameToolSetup.exe` for first installs and `GameToolUpdate.exe` for R2 updates. The update-only build refuses to run without a silent `/UPDATE=1` call and an existing per-user Inno Setup installation. An updater invocation uses `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /NORESTARTAPPLICATIONS /UPDATE=1`. Only `/UPDATE=1` causes a silent installation to reopen the installed app after files are replaced. Interactive setup retains its launch option and registers desktop/Start Menu shortcuts and uninstaller.
3. `version.json` continues to use the signed schema 1 manifest, but `app.url`, `sha256`, and `size` refer to `GameToolUpdate.exe` on R2. The existing background check, prompt, HTTPS download, and hash verification remain. The app launches the verified update-only installer and closes its GUI; the installer reopens the installed app. The updater never writes into `{app}` directly.
4. On Windows `data_root()` resolves to `%APPDATA%\GameTool`. Other operating systems keep their current user data path. No migration from onefile data is supported.
5. The Windows workflow uploads both installers; GitHub Release carries both. The deploy workflow consumes only `GameToolUpdate.exe`; `tools/release.py` uploads that update-only file to R2 and signs its hash and size into `version.json`. The existing push-to-main release and R2 deploy flow remains automatic.

## Compatibility boundary

Existing onefile clients and their data are outside the supported update path. Users install `GameToolSetup.exe` to enter the new installer-based remote update flow. The R2 artifact is guarded and cannot install a fresh copy.

## Verification

Test spec and packaging paths, installer invocation and restart contract, Windows user-data path, and manifest artifact naming. Run `rtk bun run test`, `rtk bun run lint`, and `rtk bun run typecheck` locally. Run the Windows packaging workflow after these changes are committed by the user; a macOS host cannot produce or execute the Windows installer.
