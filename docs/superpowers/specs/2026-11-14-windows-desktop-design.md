# GameTool Windows Desktop Design

## Intent

End users launch one Windows executable to run the existing Artifact Adventure flow in LDPlayer. The app shows status and a log table, Start and Stop controls, and a click timeout field in milliseconds. Click timeout means the time allowed for the screen to change after a click before retrying.

## Approach

Use the existing Python ADB frame and input adapters with a Tkinter desktop window. PyInstaller packages a Windows executable with templates, flow configuration, and ADB. This keeps all game detection and click safety in the current runner. A window capture backend is available in the CLI but would tie recognition to the resized desktop window; the desktop app uses the emulator framebuffer instead.

## Behavior

- On Start, discover one running LDPlayer instance and its ADB device. If several instances cannot be identified unambiguously, show an error and do not click.
- Capture one frame and require an actual framebuffer size of 1080×1920 and Android density of 480 DPI before creating the runner.
- Start runs on a worker thread; Stop requests cancellation between captures. All UI updates come through the Tkinter event loop.
- The log table shows time, event, and details. Runner events remain in `%LOCALAPPDATA%\GameTool\output\events.jsonl`.
- Apply validates a positive click timeout in milliseconds, persists it under the user's local application data, and updates the running runner.
- The existing pause behavior saves a screenshot and stops. Session end stops the worker after the accept click.

## Constraints

- Windows builds run through `bun run package:win` on Windows. PyInstaller cannot build a Windows executable from macOS.
- Preserve the existing AVD CLI behavior.
