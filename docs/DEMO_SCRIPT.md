# 90-second demo script

Setup before the call: `./run_demo.sh`, open http://localhost:8000, click **Open the demo workspace**. Everything shown is synthetic.

| Time | Do | Say |
|---|---|---|
| 0:00 | Production line page | "One press, one shift. OEE is 79.17 percent, from 480 planned minutes, 420 running and 380 good units. The losses bar shows where the other 100 minutes went." |
| 0:12 | Point at the hatched block, then the dotted block | "The sensors were silent from 10:00 to 10:15. That is missing data, so we say nothing about the machine there. The anomaly starts later and is a separate observation." |
| 0:25 | Click **Run analysis** | "Four roles run in order. What you see are the real steps and the tools each one used." |
| 0:35 | Drag the proposal across the calendar | "Any window I drag is checked live: part, technician, commitment, and the planned units it costs." |
| 0:45 | Inspection planner → arrival 15:00 → **Preview change** → **Apply** | "The supplier calls: the bearing arrives at 15:00, not 12:00. I get a preview first. Window A is removed because the part is not there. Window B survives." |
| 1:00 | **Run analysis again** → Work order → **Send for review** | "The draft carries its evidence. Each chip opens the record behind a statement." |
| 1:10 | Persona → Qualified operator → **Approve** → **CSV** | "A qualified operator approves. The export says proposed: TITAN never touches the equipment." |
| 1:20 | Persona → Planner → change arrival again → Work order | "If the data changes after approval, the approval is void and export is blocked. Nobody acts on a stale decision." |

If asked about AI: "This run used no model. Assisted mode lets a model choose which evidence to request, and a verifier rejects anything the evidence does not support. We have not yet verified that mode with a live model."
If asked about results: show `docs/BENCHMARK.md` and say it is synthetic, and that the fast-fault profile did not support the scheduling benefit.
