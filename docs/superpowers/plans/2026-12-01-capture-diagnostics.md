# Capture Diagnostics Implementation Plan

**Goal:** Make Windows capture and fishing detection failures reproducible from saved frames on macOS.

**Architecture:** Keep the existing normalized `Frame` and runner logic shared across capture backends. A bounded session trace records recent frames and capture metadata; on failure it saves those frames with per-detector explanations. WGC reports why it used ADB fallback, and the session logs backend changes and stale frames after clicks.

**Tech Stack:** Python, OpenCV, JSONL, pytest.

**Spec:** User's request in this chat to keep detection logic shared and log capture/detection failures clearly.

## Tasks

- [x] Add a bounded capture trace and detector explanation, with tests for saved evidence and JSON metadata.
- [x] Report WGC fallback reasons and frame source changes, with tests for timeout and window movement.
- [x] Integrate tracing into Fishing sessions and startup timeout, with tests for pause and click freshness.
- [x] Document how to inspect saved Windows frames on macOS and run focused verification.
- [x] Add Campaign-specific detector and slot explanations in the Campaign log directory.

## Constraints

- Preserve existing capture and input behavior while adding diagnostics.
- Keep normal run disk writes bounded; save frame history only on failure.
- Leave the Git index and history untouched.
