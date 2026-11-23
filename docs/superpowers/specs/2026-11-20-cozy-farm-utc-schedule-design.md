# CozyFarm UTC schedule design

## Intent

The CozyFarm desktop tab can start its existing run automatically at daily UTC times. The saved defaults are 00:00 and 07:00 UTC, with scheduling disabled. The user confirmed that the app only needs to schedule while it is open.

## Approaches

- Windows Task Scheduler would run after the app closes, but adds installation and lifecycle work the user did not request.
- **Chosen:** use the existing Tk event loop to check UTC slots while the app is open. Reuse the CozyFarm Start path and one-worker guard.

## Behavior

- Add an enable checkbox and comma-separated UTC time field to the CozyFarm tab. Save both through **Lưu cấu hình** with UIDs and the growth threshold. Accept distinct `HH:MM` values from 00:00 to 23:59; reject malformed input.
- At a saved UTC slot, atomically create a per-slot claim file before starting. This blocks duplicates across restarts, clock rollback, and two open app instances. Keep the last slot in a small status file for display and quick checks.
- If a worker is active or updates block starting, consume and log that slot. Do not overlap workers or replay a missed slot later. Manual Start remains available with the schedule disabled.
- Scheduled runs use the last saved CozyFarm settings even if the user is editing fields. Only the existing first UID is processed until later navigation work is implemented.

## Verification

Test defaults, parsing and persistence, UTC date boundaries, duplicate polling and restart, disabled state, worker overlap, and scheduled worker startup. Run the existing suite, lint, type checks, and package tests. Leave Git history untouched.
