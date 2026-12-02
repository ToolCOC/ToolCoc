# Campaign arrangement after selection

## Intent

Complete the recommended 5×5 campaign formation without moving units while the roster is still being selected. The user confirmed that the game moves a Tatari by dragging it directly from its current board cell to another cell.

## Preconditions

- Finish recalling confidently identified extra Tatari, then select the missing recommended Tatari.
- Start arrangement only when the deployed counter is 15/15 and one fresh board scan identifies each of the 15 recommended Tatari exactly once. If a unit is missing, duplicated, or ambiguous, stop and report the unresolved names and cells; send no drag.
- Reuse the campaign runtime's formation, catalog, templates, and board scan. Do not reload assets for each move.

## Movement

- The user confirmed that dragging onto an occupied cell swaps the two Tatari. Compare the current 5×5 map with the target map and compute a minimum-length swap sequence before sending any drag.
- For chains that end in an empty target, move the unit whose target is empty and continue along the opened path. For a cycle of occupied target cells, swap a misplaced unit into its target; the displaced unit takes the source cell. A cycle of length `k` needs `k - 1` drags. A chain of `k` misplaced units ending at an empty target needs `k` drags. Use deterministic row/column order to make plans reproducible.
- Predict each swap in memory, including both the dragged unit and the displaced unit. Prefer an occupied target for the first drag when the plan has one, so the live check establishes swap behavior. Do not capture after every drag. Capture and verify the first live drag, then execute the remaining precomputed drags and capture once at the end. If the first drag fails verification, send no further drags.
- The final frame must still show 15/15 and place all 15 identified Tatari at their target cells. If any identity or position is uncertain, stop, save the frame and diagnosis, and do not try an unverified corrective drag.
- Respect user Stop, drag limit, and time limit. A new run may rescan and compute a fresh plan from the actual board.

## Approaches considered

1. **Direct drag and swap — selected.** The user confirmed occupied-cell swaps. Predicting the map after each swap minimizes drags and avoids repeated captures.
2. Move through an empty buffer cell. It works without occupied-cell swaps, but adds drags for every occupied cycle.
3. Recall and re-add in target order. This repeats the slow roster search and violates the required order of operations.

## Verification

- Unit tests for minimum swaps through empty-target chains and occupied cycles, already correct boards, predicted map updates, and refusal to drag when identity or count is uncertain.
- A single bounded live drag after the roster has been fully and confidently selected. Confirm both swapped cells and the counter before allowing the rest of the precomputed sequence.

## Current limit

The AVD is at 12/15, so this design does not authorize dragging on the current board. The selection and identity fix must complete before the live movement check.
