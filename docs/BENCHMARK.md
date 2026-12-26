# Benchmark: time-split baseline vs fixed threshold

**Synthetic data only.** Labelled faults are simulated ramps; the labelled failure time is when the injected ramp reaches +3.0 mm/s. No live plant data, no replayed responses and no model calls are involved. These numbers describe the generator in `backend/titan/bench.py`, not a customer site.

- Command: `python -m titan.bench --shifts 300 --seed 11`
- Both methods score the identical shifts. The baseline is fitted only on the 3 shifts before each test shift.
- Two fault profiles are reported. `fast` was the first one written; `slow` was added after `fast` showed almost no schedulable faults. Neither is hidden, and neither is calibrated against a real machine.
- Configuration: `{"shift_min": 480, "history_shifts": 3, "fixed_limit_mm_s": 7.1, "failure_delta_mm_s": 3.0, "baseline": {"alpha": 0.3, "k": 5.0, "persist": 3}, "inspection_min": 60, "slot_step_min": 30, "unplanned_stop_min": 180, "ideal_cycle_min": 1, "fault_share": 0.5, "gap_share": 0.3, "spike_share": 0.3, "profiles": {"fast": [0.02, 0.15], "slow": [0.004, 0.02]}}`
- Raw per-shift results: `docs/benchmark/results.json`

## Profile `fast`: ramp slope 0.02 to 0.15 mm/s per minute

Sample: 300 held-out shifts (142 with a fault, 158 without), seed 11.

| Metric | Baseline (proposed) | Fixed threshold | Unit |
|---|---|---|---|
| False alarms | 0.000 (0/300) | 0.360 (108/300) | alarms per shift |
| Detected before labelled failure | 0.986 (140/142) | 0.183 (26/142) | share of labelled faults |
| Lead time | median 15, mean 19.0, min 5 (n=140) | median 4, mean 6.3, min 1 (n=26) | minutes before labelled failure, detected-in-time faults only |
| Schedule feasibility | 0.014 (2/142) | 0.000 (0/142) | share of labelled faults with a feasible planned window |
| Lost planned output | 178.3 (25320/142) | 180.0 (25560/142) | units per labelled fault |

Paired on the same faults: baseline earlier on 141, fixed threshold earlier on 1, tie or neither on 0 (n=142).

- The fixed threshold was earlier on 1 of 142 faults.
- NOT SUPPORTED: only 2 of 142 faults left room for a planned 60 minute inspection before the labelled failure. Earlier alarms did not turn into a usable schedule here.

## Profile `slow`: ramp slope 0.004 to 0.02 mm/s per minute

Sample: 300 held-out shifts (142 with a fault, 158 without), seed 11.

| Metric | Baseline (proposed) | Fixed threshold | Unit |
|---|---|---|---|
| False alarms | 0.000 (0/300) | 0.360 (108/300) | alarms per shift |
| Detected before labelled failure | 0.958 (136/142) | 0.190 (27/142) | share of labelled faults |
| Lead time | median 141, mean 161.6, min 61 (n=136) | median 36, mean 37.7, min 13 (n=27) | minutes before labelled failure, detected-in-time faults only |
| Schedule feasibility | 0.775 (110/142) | 0.000 (0/142) | share of labelled faults with a feasible planned window |
| Lost planned output | 87.0 (12360/142) | 180.0 (25560/142) | units per labelled fault |

Paired on the same faults: baseline earlier on 136, fixed threshold earlier on 0, tie or neither on 6 (n=142).


## Limits that apply to every profile

- Lost planned output depends on an ASSUMED unplanned stop of 180 minutes. Change that number and the gap changes; it is not a measured cost.
- Faults are linear ramps. Sudden failures, intermittent faults and sensor drift are not simulated.
- Machines idle well below the fixed limit in this generator, which favours any relative method. A plant whose normal level sits near the limit would narrow the gap.
- The planner only looks inside the same shift. A window in the next shift is counted as not feasible.
- One seed and one generator. Treat differences as directional, not as an effect size.
