# Game Tool v2 implementation map

Source specification: user-provided `PLAN TRIỂN KHAI v2`. Target: Android Studio AVD at
540×960 during development and LDPlayer on Windows for users. Cropped images in `assets/`
are the intended templates. No v1 compatibility is required.

1. Core vision: normalize frames, match cropped templates at configured scales, quality gates,
   color classification, optional glyph reading.
2. Safety and orchestration: shared 1-second click gate, screen router, interrupt priority,
   change wait, bounded retries, watchdog, metrics.
3. Adapters and config: ADB capture/input cross-platform, file replay, YAML validation, CLI.
4. Delivery: sample Artifact Adventure flow, calibration/debug tools, Windows packaging script,
   tests and operating instructions.

Rulings: stop after `accept` by default; pause on unknown win-rate color; keep torch counting
disabled because no `0` glyph was supplied; treat all screens after `init` as unordered; use
ADB for the default Windows runtime path so LDPlayer and AVD share coordinates. Optional
Windows dxcam capture and PostMessage/SendInput can be selected after locating a 9:16 child
viewport; these adapters still require validation on LDPlayer itself.
