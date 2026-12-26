"""Benchmark on labelled SYNTHETIC faults: time-split baseline vs fixed threshold, same held-out shifts.

Run: python -m titan.bench [--shifts 300] [--seed 11] [--out docs/benchmark]
Everything here is synthetic. Nothing in this file is a claim about a real plant.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from datetime import datetime, timedelta
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

from .domain import anomaly, solver

CONFIG: dict[str, Any] = {
    "shift_min": 480, "history_shifts": 3, "fixed_limit_mm_s": 7.1, "failure_delta_mm_s": 3.0,
    "baseline": {"alpha": 0.3, "k": 5.0, "persist": 3}, "inspection_min": 60, "slot_step_min": 30,
    "unplanned_stop_min": 180,  # ASSUMPTION used only for the lost-output comparison
    "ideal_cycle_min": 1, "fault_share": 0.5, "gap_share": 0.3, "spike_share": 0.3,
    # two fault profiles, both reported: slope range of the injected ramp in mm/s per minute
    "profiles": {"fast": [0.02, 0.15], "slow": [0.004, 0.02]},
}
T0 = datetime(2026, 1, 5, 8, 0)


def make_shift(rng: np.random.Generator, i: int, profile: str) -> dict:
    n = CONFIG["shift_min"]
    level = float(rng.uniform(2.0, 4.5))
    noise = float(rng.uniform(0.12, 0.3))
    period = float(rng.uniform(25, 60))

    def series(length: int, phase: float) -> np.ndarray:
        t = np.arange(length)
        return level + 0.3 * np.sin(2 * math.pi * t / period + phase) + rng.normal(0, noise, length)

    hist = series(n * CONFIG["history_shifts"], 0.0)
    x = series(n, float(rng.uniform(0, 6)))
    fault = bool(rng.random() < CONFIG["fault_share"])
    onset = failure = None
    if fault:
        onset = int(rng.integers(90, 330))
        slope = float(rng.uniform(*CONFIG["profiles"][profile]))  # mm/s per minute
        ramp = np.clip((np.arange(n) - onset) * slope, 0, None)
        x = x + ramp
        failure = onset + int(math.ceil(CONFIG["failure_delta_mm_s"] / slope))  # labelled: ramp reaches +3.0 mm/s
    values: list[float | None] = [float(v) for v in x]
    if rng.random() < CONFIG["spike_share"]:
        for j in rng.integers(0, n, 2):
            if not fault or j < (onset or n):
                values[int(j)] = float((values[int(j)] or 0.0) + rng.uniform(3, 6))  # single-sample outlier, not a fault
    gap = None
    if rng.random() < CONFIG["gap_share"]:
        g0 = int(rng.integers(20, n - 60))
        g1 = g0 + int(rng.integers(5, 40))
        gap = (g0, g1)
        for j in range(g0, g1):
            values[j] = None
    return {"id": i, "level": level, "noise": noise, "fault": fault, "onset": onset, "failure": failure, "gap": gap,
            "hist": [float(v) for v in hist], "values": values, "part_eta": int(rng.integers(0, 300)) if fault else None}


def judge(shift: dict, alarms: list[anomaly.Alarm]) -> dict:
    onset = shift["onset"]
    false = [a for a in alarms if onset is None or a.confirm_idx < onset]
    true = [a for a in alarms if onset is not None and a.confirm_idx >= onset]
    alarm_at = true[0].confirm_idx if true else None
    lead = None
    if alarm_at is not None and shift["failure"] is not None:
        lead = shift["failure"] - alarm_at  # minutes of warning before the labelled failure; negative = too late
    return {"false_alarms": len(false), "alarm_at": alarm_at, "lead_min": lead}


def schedule(shift: dict, alarm_at: int | None) -> dict:
    """Can a 60 minute inspection be placed after the alarm, after the part arrives and before the labelled failure?"""
    n, dur = CONFIG["shift_min"], CONFIG["inspection_min"]
    unplanned = CONFIG["unplanned_stop_min"] / CONFIG["ideal_cycle_min"]
    if alarm_at is None:
        return {"feasible": False, "lost_units": unplanned, "why": "no alarm"}
    first = math.ceil((alarm_at + 1) / CONFIG["slot_step_min"]) * CONFIG["slot_step_min"]
    cands = [solver.Candidate(f"s{m_}", T0 + timedelta(minutes=m_), T0 + timedelta(minutes=m_ + dur)) for m_ in range(first, n - dur + 1, CONFIG["slot_step_min"])]
    deadline = T0 + timedelta(minutes=min(shift["failure"], n))
    p = solver.Problem(candidates=cands, shift=(T0, T0 + timedelta(minutes=n)), ideal_cycle_min=Fraction(CONFIG["ideal_cycle_min"]),
                       part=solver.PartReq("P", True, 1, 0, T0 + timedelta(minutes=shift["part_eta"])), qualification="v",
                       technicians=[solver.TechWindow("T", "v", T0, T0 + timedelta(minutes=n))], deadline=deadline)
    sol = solver.solve(p)
    if sol.recommended is None:
        return {"feasible": False, "lost_units": unplanned, "why": "no window before the labelled failure"}
    v = next(x for x in sol.verdicts if x.key == sol.recommended)
    return {"feasible": True, "lost_units": float(v.lost_units), "why": "planned"}


def run(shifts: int, seed: int, profile: str) -> dict:
    rng = np.random.default_rng(seed)
    b = CONFIG["baseline"]
    rows = []
    for i in range(shifts):
        s = make_shift(rng, i, profile)
        base = anomaly.train(s["hist"], b["alpha"], b["k"], b["persist"])  # history only: time split
        assert base is not None
        res = {"baseline": judge(s, anomaly.detect(base, s["values"])), "fixed": judge(s, anomaly.detect_fixed(CONFIG["fixed_limit_mm_s"], s["values"]))}
        for m_ in res.values():
            m_["schedule"] = schedule(s, m_["alarm_at"]) if s["fault"] else None
        rows.append({"id": i, "level": round(s["level"], 3), "noise": round(s["noise"], 3), "fault": s["fault"], "onset": s["onset"],
                     "failure": s["failure"], "gap": s["gap"], "part_eta": s["part_eta"], **res})
    faults = [r for r in rows if r["fault"]]

    def summarise(m_: str) -> dict:
        fa = sum(r[m_]["false_alarms"] for r in rows)
        leads = [r[m_]["lead_min"] for r in faults if r[m_]["lead_min"] is not None]
        in_time = [x for x in leads if x > 0]
        feas = sum(1 for r in faults if r[m_]["schedule"]["feasible"])
        lost = sum(r[m_]["schedule"]["lost_units"] for r in faults)
        return {
            "false_alarms": {"numerator": fa, "denominator": len(rows), "unit": "alarms per shift", "value": fa / len(rows)},
            "detected_before_failure": {"numerator": len(in_time), "denominator": len(faults), "unit": "share of labelled faults", "value": len(in_time) / len(faults)},
            "lead_time_min": {"n": len(in_time), "unit": "minutes before labelled failure, detected-in-time faults only",
                              "median": statistics.median(in_time) if in_time else None, "mean": statistics.fmean(in_time) if in_time else None,
                              "min": min(in_time) if in_time else None},
            "schedule_feasible": {"numerator": feas, "denominator": len(faults), "unit": "share of labelled faults with a feasible planned window", "value": feas / len(faults)},
            "lost_planned_output": {"numerator": lost, "denominator": len(faults), "unit": "units per labelled fault", "value": lost / len(faults),
                                    "note": f"uses the ASSUMED {CONFIG['unplanned_stop_min']} min unplanned stop when no window was feasible"},
        }

    out = {"kind": "synthetic benchmark", "profile": profile, "seed": seed, "sample_size": {"shifts": len(rows), "fault_shifts": len(faults), "normal_shifts": len(rows) - len(faults)},
           "config": CONFIG, "versions": {"anomaly": anomaly.VERSION, "solver": solver.VERSION},
           "methods": {"baseline": summarise("baseline"), "fixed": summarise("fixed")}, "rows": rows}
    both = [(r["baseline"]["lead_min"], r["fixed"]["lead_min"]) for r in faults]
    out["paired"] = {
        "baseline_earlier": sum(1 for a, f in both if a is not None and (f is None or a > f)),
        "fixed_earlier": sum(1 for a, f in both if f is not None and (a is None or f > a)),
        "tie_or_neither": sum(1 for a, f in both if (a is None and f is None) or (a is not None and a == f)), "n": len(both)}
    return out


def _section(res: dict) -> list[str]:
    b, f = res["methods"]["baseline"], res["methods"]["fixed"]

    def row(label: str, key: str, fmt: str = "{:.3f}") -> str:
        x, y = b[key], f[key]
        return f"| {label} | {fmt.format(x['value'])} ({x['numerator']:g}/{x['denominator']}) | {fmt.format(y['value'])} ({y['numerator']:g}/{y['denominator']}) | {x['unit']} |"

    def lead(x: dict) -> str:
        return "n/a" if x["median"] is None else f"median {x['median']:g}, mean {x['mean']:.1f}, min {x['min']:g} (n={x['n']})"

    lo, hi = res["config"]["profiles"][res["profile"]]
    notes = []
    if b["false_alarms"]["value"] > f["false_alarms"]["value"]:
        notes.append(f"REGRESSION: the baseline raises more false alarms than the fixed threshold ({b['false_alarms']['numerator']} vs {f['false_alarms']['numerator']}).")
    if res["paired"]["fixed_earlier"]:
        notes.append(f"The fixed threshold was earlier on {res['paired']['fixed_earlier']} of {res['paired']['n']} faults.")
    if b["schedule_feasible"]["value"] < 0.5:
        notes.append(f"NOT SUPPORTED: only {b['schedule_feasible']['numerator']} of {b['schedule_feasible']['denominator']} faults left room for a planned "
                     f"{res['config']['inspection_min']} minute inspection before the labelled failure. Earlier alarms did not turn into a usable schedule here.")
    return [
        f"## Profile `{res['profile']}`: ramp slope {lo} to {hi} mm/s per minute", "",
        f"Sample: {res['sample_size']['shifts']} held-out shifts ({res['sample_size']['fault_shifts']} with a fault, {res['sample_size']['normal_shifts']} without), seed {res['seed']}.", "",
        "| Metric | Baseline (proposed) | Fixed threshold | Unit |", "|---|---|---|---|",
        row("False alarms", "false_alarms"), row("Detected before labelled failure", "detected_before_failure"),
        f"| Lead time | {lead(b['lead_time_min'])} | {lead(f['lead_time_min'])} | {b['lead_time_min']['unit']} |",
        row("Schedule feasibility", "schedule_feasible"), row("Lost planned output", "lost_planned_output", "{:.1f}"), "",
        f"Paired on the same faults: baseline earlier on {res['paired']['baseline_earlier']}, fixed threshold earlier on {res['paired']['fixed_earlier']}, "
        f"tie or neither on {res['paired']['tie_or_neither']} (n={res['paired']['n']}).", "", *[f"- {x}" for x in notes], ""]


def report(all_res: dict) -> str:
    first = next(iter(all_res["profiles"].values()))
    cfg = first["config"]
    return "\n".join([
        "# Benchmark: time-split baseline vs fixed threshold", "",
        "**Synthetic data only.** Labelled faults are simulated ramps; the labelled failure time is when the injected ramp reaches "
        f"+{cfg['failure_delta_mm_s']} mm/s. No live plant data, no replayed responses and no model calls are involved. "
        "These numbers describe the generator in `backend/titan/bench.py`, not a customer site.", "",
        f"- Command: `python -m titan.bench --shifts {first['sample_size']['shifts']} --seed {first['seed']}`",
        f"- Both methods score the identical shifts. The baseline is fitted only on the {cfg['history_shifts']} shifts before each test shift.",
        "- Two fault profiles are reported. `fast` was the first one written; `slow` was added after `fast` showed almost no schedulable faults. Neither is hidden, and neither is calibrated against a real machine.",
        f"- Configuration: `{json.dumps(cfg)}`", "- Raw per-shift results: `docs/benchmark/results.json`", "",
        *[line for r in all_res["profiles"].values() for line in _section(r)],
        "## Limits that apply to every profile", "",
        f"- Lost planned output depends on an ASSUMED unplanned stop of {cfg['unplanned_stop_min']} minutes. Change that number and the gap changes; it is not a measured cost.",
        "- Faults are linear ramps. Sudden failures, intermittent faults and sensor drift are not simulated.",
        "- Machines idle well below the fixed limit in this generator, which favours any relative method. A plant whose normal level sits near the limit would narrow the gap.",
        "- The planner only looks inside the same shift. A window in the next shift is counted as not feasible.",
        "- One seed and one generator. Treat differences as directional, not as an effect size.", ""])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shifts", type=int, default=300)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--out", default="docs/benchmark")
    a = ap.parse_args()
    res: dict[str, Any] = {"kind": "synthetic benchmark", "profiles": {p: run(a.shifts, a.seed, p) for p in CONFIG["profiles"]}}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    (out.parent / "BENCHMARK.md").write_text(report(res), encoding="utf-8")
    for name, r in res["profiles"].items():
        print(name, json.dumps({m_: {k: (v.get("value", v.get("median"))) for k, v in d.items()} for m_, d in r["methods"].items()}), r["paired"])


if __name__ == "__main__":
    main()
