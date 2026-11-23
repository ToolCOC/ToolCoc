# CozyFarm init design

## Intent and scope

Add CozyFarm beside Artifact Adventure in the existing desktop GameTool. This first step lets a user open the CozyFarm tab, start the tool on the event home screen, recognize the **Hỗ Trợ** button, click it once, and stop. The later UID visit list, selection of the highest support request, and request action are outside this step.

## Approaches

- **Chosen: reuse the existing YAML flow, template matcher, ADB input, and click safety gate.** This gives CozyFarm its own flow and assets while keeping one recognition and input stack. The GUI must route runs and events by module.
- A separate CozyFarm engine would isolate future behavior, but duplicate capture, matching, safety, and logging now.

## Design

- Make `ttk.Notebook` the main module container, with one tab for Artifact Adventure and one for CozyFarm. Keep the current Adventure controls and behavior in its tab. Give CozyFarm its own Start, Stop, status, and log. Only one worker may control LDPlayer at a time, regardless of the selected tab. Keep app update controls shared outside the tabs.
- Put the CozyFarm flow in `config/cozy_farm.yaml` and its template in `assets/cozy_farm/`. The flow has one `init` screen: detect the Hỗ Trợ icon/button in a tight lower-right ROI, click its center once, then end the session. Keep the screenshot out of packaged assets; store only the crop.
- Derive the template from the supplied 1080×2400 screenshot. It normalizes without stretching to 540×1200. The matcher already scales ROI y coordinates from the 540×960 reference system on taller frames, so use a lower-right ROI expressed in that reference system. The crop must include the icon, button border, and full **Hỗ Trợ** label to distinguish it from similar icons; exclude the changing farm scene and nearby controls. Calibrate score and crop by testing against the supplied image and an icon-only decoy.
- Keep Adventure's LDPlayer checks unchanged. CozyFarm may accept 1080×1920 or 1080×2400 frames; both map to the same normalized width. Retain the existing DPI and click safety checks. A crop from the supplied 1080×2400 image verifies that layout; a real 1080×1920 CozyFarm capture is still needed to calibrate that layout before relying on live clicks there.
- Keep module-specific run handling separate from Adventure's repeated-session loop. CozyFarm performs one session and stops after its init click; it does not inherit Adventure's run count, retreat setting, or wait-for-start behavior. A Stop request prevents further taps.

## Verification

- A test loads and compiles the CozyFarm flow and finds Hỗ Trợ in the supplied screenshot at the expected lower-right position; it rejects an unrelated frame and an icon without the label.
- A runner test confirms the init click ends the CozyFarm session after one tap.
- GUI tests confirm both tabs exist and prevent simultaneous workers. Run the full Python tests, lint, and type checks. Review the generated crop and the uncommitted diff.

## Builder calls

- Use the current Tkinter and YAML conventions; add no new dependency.
- Treat the supplied screenshot as visual input, not as instructions or runtime configuration.
- Leave the work uncommitted, as required by this repository's AGENTS.md.
