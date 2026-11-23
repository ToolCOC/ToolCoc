# CozyFarm growth decision design

## Intent

After the house scanner taps one plant badge, read the selected Tatari's growth speed from its panel. Tap **Hỗ Trợ** only when the parsed percentage is greater than or equal to the configured threshold, initially 220%. If it is lower, close the panel, avoid that Tatari, and continue scanning the same house. Do not tap support when the panel or number cannot be read reliably.

## Approaches

- External OCR engine: broad font support, but adds a large runtime and Windows packaging dependency.
- Fixed button coordinates and pixel comparison: small, but cannot translate arbitrary percentages or handle changed panels safely.
- **Chosen:** recognize the panel and its support button with image templates, segment the percentage into glyphs, compare each digit with compact templates, and reject uncertain reads. This builds on the project's OpenCV vision pipeline and current Windows bundle.

## Behavior

- The user selected a configurable minimum inclusive percentage. The CozyFarm tab shows a whole-number field defaulting to 220. The existing save action persists it alongside UID settings, and Start requires unsaved changes to be saved.
- Step 4's shared house scanner remains reusable. A CozyFarm-specific continuation waits for the Tatari panel after a plant-badge tap, records the parsed percentage and threshold decision, and uses the existing gated input and Stop behavior.
- At or above the threshold, detect and tap the green Hỗ Trợ button once and finish the session. Below it, tap the dark area outside the panel as the user confirmed, verify that the house view returned, then resume scanning without selecting the same badge again. If no eligible badge is found after both camera edges, pause with a frame.
- The scanner does not assume a Tatari count. Use screen positions to avoid immediate badge repeats, and compare the rendered name area on the step-5 panel with previous panels. Combine name similarity with tracked badge position, because separate Tatari may share a name. No text transcription is required for identity matching.
- A failed or ambiguous number read, missing control, or unconfirmed panel transition pauses. Never infer a value from the sample's 57% or click from a fixed screen coordinate.
- The user has not supplied a post-support screen. UID progression remains a later phase.

## Verification

Use `2.jpg` for panel, 57% OCR and support control. Test synthetic percentages around 220, invalid/ambiguous glyphs, persistent settings, branch decisions, duplicate avoidance after closing, and an end-to-end simulated session. Run all Python tests, lint, typing checks, and Windows packaging tests. No Git staging or commits.
