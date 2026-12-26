# Design references: what was used and what differs

The three images in `spec/Reference_Images/` are concept mockups. They were inspected at original size and used for hierarchy and information structure. No image is rendered in the application.

| Reference | Used | Intentional deviations |
|---|---|---|
| 01 Production line | Eyebrow + page title, three-figure KPI band, line schematic above two sensor strips with a "Gap" block and an "Anomaly" marker, decision note with an Ask prompt on the right | The gap is hatched and labelled "No data" with its times, and the anomaly is a dotted band with a ▲ label, so neither depends on colour. A shift calendar with a draggable proposal, a schedule table and a cycle-loss bar were added below, because the specification requires them and the mockup has no place for them. A run panel shows the real steps. The KPI labels add their denominators ("of 480 planned"). |
| 02 Inspection planner | Constraint / Original / Updated / Decision table with spare arrival, each window and the sensor gap; decision note with per-window verdicts | Decisions are tags with a symbol (✓ ✕ ▲). An editable assumption with preview and undo, the calendar, and the demo-input editor were added. A stale banner appears when data changed after the last analysis. |
| 03 Work order | Draft sheet with accent rule, status pill, decision rows, appearance studio with six swatch cards on the right | The sheet lists evidence chips, removed windows with reasons, technician, lost output and review state. The studio shows a mode switch and save / undo / discard / reset; the full controls live in the Appearance drawer and Settings. |

Brand: the logo is an original mark (a shift bar with one reserved window), not the nested-square mark of the mockups. Navigation has eight entries instead of three; it sits on its own row under the brand and tools. Figures are computed, so they differ from the mockups wherever the data differs (for example the anomaly is confirmed a few minutes after the injected onset).

Known visual defects
- At 390 px wide tables scroll sideways inside their panel; the calendar is below the first screen.
- Light variants of the dark presets (and the reverse) are derived by rule and look plainer than the native ones.
- Runs finish in a fraction of a second, so the step list changes almost at once.
- Type is the system font stack; no web fonts are loaded.
