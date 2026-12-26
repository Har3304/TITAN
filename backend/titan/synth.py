"""Synthetic data generator. Produces dataset rows from scenario INPUTS; it never computes an
outcome. The rows go through the normal ingestion path, exactly like an upload."""
from __future__ import annotations

import csv
import io
import math
from datetime import date, datetime, time, timedelta

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

HM = r"^([01]\d|2[0-3]):[0-5]\d$"
MACHINES = [("FEED", "Feed"), ("PRESS", "Press"), ("INSPECT", "Inspect"), ("PACK", "Pack")]
ORDER = ["equipment", "sensors", "shifts", "readings", "machine_states", "quality_counts", "technicians", "work_orders", "parts",
         "commitments", "slots"]


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: date = date(2026, 12, 14)
    shift_start: str = Field("08:30", pattern=HM)
    planned_min: int = Field(480, ge=0, le=1440)
    running_min: int = Field(420, ge=0, le=1440)
    ideal_cycle_min: float = Field(1, gt=0, le=600)
    total: int = Field(400, ge=0, le=1_000_000)
    good: int = Field(380, ge=0, le=1_000_000)
    independent_counts: bool = True
    gap: list[str] | None = ["10:00", "10:15"]
    anomaly: str | None = "11:00"
    part_eta: list[str] = ["12:00", "15:00"]  # [as planned, delayed]; only the first is seeded
    slots: list[list[str]] = [["13:00", "14:00"], ["15:30", "16:30"]]
    seed: int = Field(7, ge=0, le=2**31 - 1)
    history_shifts: int = Field(3, ge=0, le=10)

    @field_validator("gap")
    @classmethod
    def _gap(cls, v):
        if v is not None and (len(v) != 2 or v[0] >= v[1]):
            raise ValueError("gap must be [start, end] with start before end")
        return v

    @field_validator("slots")
    @classmethod
    def _slots(cls, v):
        if len(v) > 8 or any(len(s) != 2 for s in v):
            raise ValueError("slots must be up to 8 [start, end] pairs")
        return v

    @field_validator("part_eta")
    @classmethod
    def _eta(cls, v):
        if not 1 <= len(v) <= 2:
            raise ValueError("part_eta must be [planned] or [planned, delayed]")
        return v


def _at(day: date, hm: str) -> datetime:
    h, mi = hm.split(":")
    return datetime.combine(day, time(int(h), int(mi)))


def _iso(d: datetime) -> str:
    return d.isoformat()


def generate(sc: Scenario) -> dict[str, list[dict]]:
    import re

    for hm in [*(sc.gap or []), *([sc.anomaly] if sc.anomaly else []), *sc.part_eta, *[x for s in sc.slots for x in s]]:
        if not re.match(HM, hm):
            raise ValueError(f"'{hm}' is not a HH:MM time")
    rng = np.random.default_rng(sc.seed)
    start = _at(sc.day, sc.shift_start)
    length = sc.planned_min if sc.planned_min > 0 else 480
    end = start + timedelta(minutes=length)
    brk = 0 if sc.planned_min > 0 else length  # zero planned time = a shift fully covered by a planned break
    out: dict[str, list[dict]] = {k: [] for k in ORDER}

    out["equipment"] = [
        {"key": "P1", "name": "Plant 1", "kind": "plant"},
        {"key": "L1", "name": "Line 1", "kind": "line", "parent_key": "P1"},
        *[{"key": k, "name": n, "kind": "machine", "parent_key": "L1", "position": i + 1, "ideal_cycle_min": sc.ideal_cycle_min}
          for i, (k, n) in enumerate(MACHINES)],
    ]
    out["sensors"] = [{"key": f"{k}-VIB", "equipment_key": k, "quantity": "vibration_velocity", "unit": "mm/s", "sample_interval_s": 60,
                       "fixed_limit": 7.1} for k, _ in MACHINES]
    # the temperature sensor reports in Fahrenheit on purpose: unit alignment is part of the pipeline
    out["sensors"].append({"key": "PRESS-TEMP", "equipment_key": "PRESS", "quantity": "temperature", "unit": "degF",
                           "sample_interval_s": 60, "fixed_limit": 185.0})
    out["shifts"] = [{"key": f"S-{sc.day.isoformat()}", "line_key": "L1", "start": _iso(start), "end": _iso(end), "planned_break_min": brk}]

    gap = (_at(sc.day, sc.gap[0]), _at(sc.day, sc.gap[1])) if sc.gap else None
    onset = _at(sc.day, sc.anomaly) if sc.anomaly else None

    def vib(t: datetime, i: int, phase: float, fault: bool) -> float:
        v = 2.8 + 0.35 * math.sin(2 * math.pi * i / 37 + phase) + float(rng.normal(0, 0.18))
        if fault and onset is not None and t >= onset:
            dt = (t - onset).total_seconds() / 60
            v += min(2.5, 0.25 * (dt + 1)) if dt < 45 else max(0.0, 2.5 - 0.1 * (dt - 45))
        return round(v, 3)

    readings: list[dict] = []
    for d in range(sc.history_shifts, 0, -1):  # history for the time-split baseline (PRESS only, no fault)
        h0 = start - timedelta(days=d)
        for i in range(length):
            t = h0 + timedelta(minutes=i)
            readings.append({"sensor_key": "PRESS-VIB", "ts": _iso(t), "value": vib(t, i, 0.4 * d, False), "unit": "mm/s"})
            readings.append({"sensor_key": "PRESS-TEMP", "ts": _iso(t), "unit": "degF",
                             "value": round((61 + 1.5 * math.sin(i / 90) + float(rng.normal(0, 0.3))) * 9 / 5 + 32, 2)})
    for mi, (k, _) in enumerate(MACHINES):
        for i in range(length):
            t = start + timedelta(minutes=i)
            if k == "PRESS" and gap and gap[0] <= t < gap[1]:
                continue  # sensor outage: rows are simply absent
            readings.append({"sensor_key": f"{k}-VIB", "ts": _iso(t), "value": vib(t, i, mi * 0.9, k == "PRESS"), "unit": "mm/s"})
            if k == "PRESS":
                hot = 3.0 if onset is not None and t >= onset else 0.0
                c = 61 + 1.5 * math.sin(i / 90) + hot + float(rng.normal(0, 0.3))
                readings.append({"sensor_key": "PRESS-TEMP", "ts": _iso(t), "value": round(c * 9 / 5 + 32, 2), "unit": "degF"})
    out["readings"] = readings

    def states(key: str, stop_min: int, offset: int, reason: str) -> list[dict]:
        if sc.planned_min == 0:
            return []
        stop_min = max(0, min(stop_min, length))
        s0 = start + timedelta(minutes=min(offset, length - stop_min))
        s1 = s0 + timedelta(minutes=stop_min)
        rows = []
        if s0 > start:
            rows.append({"equipment_key": key, "start": _iso(start), "end": _iso(s0), "state": "running"})
        if stop_min:
            rows.append({"equipment_key": key, "start": _iso(s0), "end": _iso(s1), "state": "stopped", "reason": reason})
        if end > s1:
            rows.append({"equipment_key": key, "start": _iso(s1), "end": _iso(end), "state": "running"})
        return rows

    shift_key = out["shifts"][0]["key"]
    out["machine_states"] = states("PRESS", sc.planned_min - sc.running_min, 190, "Unplanned stop: operator check")
    out["quality_counts"] = [{"equipment_key": "PRESS", "shift_key": shift_key, "total": sc.total, "good": sc.good,
                              "independent": sc.independent_counts}]
    for i, k in enumerate(["FEED", "INSPECT", "PACK"]):
        stop = 12 + 9 * i
        if sc.planned_min > stop:
            run = sc.planned_min - stop
            tot = int(run / sc.ideal_cycle_min * (0.97 - 0.01 * i))
            out["machine_states"] += states(k, stop, 95 + 60 * i, "Changeover")
            out["quality_counts"].append({"equipment_key": k, "shift_key": shift_key, "total": tot, "good": max(0, tot - 4 - 3 * i),
                                          "independent": False})

    out["technicians"] = [
        {"key": "T-01", "name": "A. Rao", "qualification": "vibration-inspection", "start": _iso(start), "end": _iso(end)},
        {"key": "T-02", "name": "M. Iyer", "qualification": "mechanical", "start": _iso(start), "end": _iso(end)},
    ]
    out["work_orders"] = [
        {"key": "WO-1041", "equipment_key": "PRESS", "kind": "lubrication", "status": "completed", "technician_key": "T-02",
         "start": _iso(start - timedelta(days=3)), "end": _iso(start - timedelta(days=3) + timedelta(minutes=30)), "summary": "Scheduled lubrication of press spindle"},
        {"key": "WO-1047", "equipment_key": "PRESS", "kind": "inspection", "status": "completed", "technician_key": "T-01",
         "start": _iso(start - timedelta(days=14)), "end": _iso(start - timedelta(days=14) + timedelta(minutes=45)), "summary": "Routine vibration route, no findings recorded"},
        {"key": "WO-1052", "equipment_key": "PACK", "kind": "belt-change", "status": "scheduled", "technician_key": "T-02",
         "start": _iso(start + timedelta(minutes=30)), "end": _iso(start + timedelta(minutes=60)), "summary": "Replace packer infeed belt"},
    ]
    out["parts"] = [{"sku": "BRG-6204", "name": "Press spindle bearing kit", "equipment_key": "PRESS", "qty_required": 1, "on_hand": 0,
                     "eta": _iso(_at(sc.day, sc.part_eta[0])), "supplier": "Synthetic Bearings Ltd", "unit_cost": 148.0}]
    out["commitments"] = [{"key": "CM-01", "equipment_key": "PRESS", "units_due": int(sc.good * 0.75), "due_at": _iso(end),
                           "customer": "Synthetic customer A"}]
    out["slots"] = [{"key": f"W-{chr(65 + i)}", "equipment_key": "PRESS", "start": _iso(_at(sc.day, s)), "end": _iso(_at(sc.day, e)),
                     "qualification": "vibration-inspection", "part_sku": "BRG-6204", "deadline": _iso(end)}
                    for i, (s, e) in enumerate(sc.slots)]
    return out


def to_csv(rows: list[dict]) -> str:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def main() -> None:  # python -m titan.synth out_dir [seed]
    import sys
    from pathlib import Path

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "synthetic_data")
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 7
    out.mkdir(parents=True, exist_ok=True)
    data = generate(Scenario(seed=seed))
    for i, name in enumerate(ORDER):
        (out / f"{i + 1:02d}_{name}.csv").write_text(to_csv(data[name]), encoding="utf-8")
    print(f"wrote {len(ORDER)} files to {out} (import them in this order)")


if __name__ == "__main__":
    main()
