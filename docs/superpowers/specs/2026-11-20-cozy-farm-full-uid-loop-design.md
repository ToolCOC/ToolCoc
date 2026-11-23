# CozyFarm full UID loop design

## Intent

Continue the first-five-step CozyFarm flow through the entire saved UID list. After supporting an eligible Tatari, confirm the **Đã được hỗ trợ** status from `3.jpg`, close the Tatari panel by tapping the dark area, and continue scanning the same house. When both horizontal edges are exhausted, click the common X button, verify that the step-2 support list returned, then search the next UID. After the last UID returns to step 2, finish the run. The user selected one pass through the list.

## Constraints

- A house can have any number of marked Tatari, including none. The scanner retains bounded pan attempts and must not repeat marked Tatari.
- Reuse the shared house scanner and common close-icon asset. The X crop belongs in `assets/common` and its detector must accept a caller-provided ROI so other modules can reuse it.
- Do not assume a successful support click: wait for the specific status text before marking the Tatari complete.
- Every new UID entry clears the previous field contents first. The existing ADB replace-text path already moves to the end, deletes up to the 32-character UID limit, then types the new UID; tests must prove this is used on every iteration.
- Preserve one action gate and Stop behavior across all UIDs. Keep the existing 40-click-per-minute bound.

## Approach

Extend `CozyFarmGrowthRunner` with explicit phases for support confirmation, house exit, and return to the support list. Keep `HouseScanRunner` reusable by exposing a default scan-exhausted hook; CozyFarm overrides it to exit the house. On confirmed step 2, reset only the per-house and base screen state, set the next UID as the text value, and resume at `support_search`. The last UID ends the session on step 2.

## Failure behavior

Pause with a screenshot if the supported status, panel closure, close icon, or return to step 2 cannot be confirmed. Do not advance to the next UID on an unconfirmed screen. A house with no eligible Tatari still exits and proceeds to the next UID. No Git staging or commits.
