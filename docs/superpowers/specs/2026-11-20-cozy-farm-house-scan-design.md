# CozyFarm house scan design

## Intent

After selecting a player's profile, the tool must confirm that the visit opened, zoom the game camera out to its limit, scan the house horizontally, and tap a visible plant badge above any eligible Tatari. It stops immediately after that tap; later steps and UID progression remain outside this phase.

## Scope and constraints

- Reuse the existing CozyFarm search flow, screenshot normalizer, ADB tap/swipe input, safety gate, Stop button, and session logging.
- Detect arrival from the **Thích** button in the supplied `1.jpg`; do not tap that button. The button is common to house visits in other modules, so its asset and detector belong to the shared house module.
- Search for the green circular sprout badge, then tap the **badge itself**, as clarified by the user. Even if a house contains several marked Tatari, tap only one badge and end step 4 immediately.
- Each house can have a different layout. Scan to both horizontal camera limits, checking each view. Do not depend on fixed Tatari or house coordinates.
- The tool runs against LDPlayer on Windows. The current workspace cannot execute LDPlayer, so image fixtures and simulated inputs verify the control logic; actual zoom behavior still needs a Windows run.

## Approaches

1. Fixed counts of F5 presses and horizontal swipes: simple but can stop short or waste time when camera state and house width differ.
2. **Selected:** apply one zoom/pan action at a time and compare stable map features in successive screenshots. Stop zoom when scale stops decreasing, stop each pan direction when horizontal displacement stops, and cap attempts so a failed gesture cannot loop indefinitely.

The user directed a sweep to the maximum left and right without house-specific screenshots. A tight plant-badge template is matched at several scales to cover the unknown zoomed-out badge size. The detector excludes the fixed header and footer. A missing badge after both edges pauses with a captured frame rather than tapping another object. A successful tap marks the session finished before another frame is processed.

## Interfaces

- A reusable `HouseScanRunner` in `gametool.house` wraps the compiled first-three-step flow and continues when `profile_support` completes. It accepts arrival and target detectors from the caller. The shared house module supplies the Like detector; CozyFarm supplies only the plant target through `gametool.cozy_farm_vision`.
- `AdbInput` still supplies taps and swipes; a Windows LDPlayer host-key adapter supplies F5 zoom-out presses through the same stop and click gate.
- The GUI reports house arrival, zoom/pan progress, successful badge tap, and controlled pause reasons.

## Verification

Use the supplied screenshot to verify the Like button and three instances of the plant badge. Simulated frames verify zoom convergence, both pan boundaries, badge detection, Stop behavior, and no badge outcome. Full Python tests, lint, mypy, and package tests must pass. No Git staging or commits.
