"""Loads stored records and calls the domain functions. Every number shown anywhere comes from here."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .domain import anomaly, oee, solver, telemetry


class Missing(Exception):
    """A dependency the calculation needs is not in the workspace."""


@dataclass
class Scope:
    ws_id: str
    machine: m.Equipment
    shift: m.Shift

    @property
    def interval(self) -> tuple[datetime, datetime]:
        return (self.shift.start, self.shift.end)


def _hm(t: datetime | None) -> str | None:
    return t.strftime("%H:%M") if t else None


def resolve_scope(db: Session, ws_id: str, machine_key: str | None = None, shift_key: str | None = None) -> Scope:
    q = select(m.Equipment).where(m.Equipment.workspace_id == ws_id, m.Equipment.kind == "machine")
    machines = list(db.execute(q.order_by(m.Equipment.position, m.Equipment.key)).scalars())
    if not machines:
        raise Missing("No machines yet. Import equipment first.")
    machine = next((x for x in machines if x.key == machine_key), None) if machine_key else None
    if machine is None:
        if machine_key:
            raise Missing(f"Machine '{machine_key}' is not in this workspace.")
        slot_keys = set(db.execute(select(m.Slot.equipment_key).where(m.Slot.workspace_id == ws_id)).scalars())
        machine = next((x for x in machines if x.key in slot_keys), machines[0])
    sq = select(m.Shift).where(m.Shift.workspace_id == ws_id)
    shift = db.execute(sq.where(m.Shift.key == shift_key)).scalar_one_or_none() if shift_key else \
        db.execute(sq.order_by(m.Shift.start.desc())).scalars().first()
    if shift is None:
        raise Missing("No shift calendar yet. Import shifts first.")
    return Scope(ws_id, machine, shift)


# ---- OEE -------------------------------------------------------------------------------------------
def stops(db: Session, sc: Scope) -> list[tuple[datetime, datetime]]:
    rows = db.execute(select(m.MachineState).where(m.MachineState.workspace_id == sc.ws_id, m.MachineState.equipment_key == sc.machine.key,
                                                   m.MachineState.state == "stopped", m.MachineState.end > sc.shift.start,
                                                   m.MachineState.start < sc.shift.end).order_by(m.MachineState.start)).scalars()
    return [(max(r.start, sc.shift.start), min(r.end, sc.shift.end)) for r in rows]


def oee_inputs(db: Session, sc: Scope) -> dict:
    missing: list[str] = []
    length = Fraction(int((sc.shift.end - sc.shift.start).total_seconds()), 60)
    planned = length - Fraction(str(sc.shift.planned_break_min))
    states = list(db.execute(select(m.MachineState).where(
        m.MachineState.workspace_id == sc.ws_id, m.MachineState.equipment_key == sc.machine.key, m.MachineState.state == "running",
        m.MachineState.end > sc.shift.start, m.MachineState.start < sc.shift.end)).scalars())
    running = sum((solver.overlap_min((s.start, s.end), sc.interval) for s in states), Fraction(0))
    if not states and planned > 0:
        missing.append("machine states (running time)")
    qc = db.execute(select(m.QualityCount).where(m.QualityCount.workspace_id == sc.ws_id, m.QualityCount.equipment_key == sc.machine.key,
                                                 m.QualityCount.shift_key == sc.shift.key)).scalar_one_or_none()
    if qc is None:
        missing.append("quality counts")
    if sc.machine.ideal_cycle_min is None:
        missing.append("ideal cycle")
    return {
        "planned_min": float(planned), "running_min": float(running),
        "ideal_cycle_min": sc.machine.ideal_cycle_min, "total": qc.total if qc else None, "good": qc.good if qc else None,
        "independent_counts": bool(qc.independent) if qc else None, "missing": missing,
        "sources": {"planned_min": f"shift {sc.shift.key}: length minus planned breaks", "running_min": f"{len(states)} running interval(s)",
                    "counts": f"quality_counts batch {qc.batch_id}" if qc else None, "ideal_cycle_min": f"equipment {sc.machine.key}"},
    }


def oee_report(db: Session, sc: Scope) -> dict:
    inp = oee_inputs(db, sc)
    if inp["missing"]:
        return {"inputs": inp, "result": {"status": "missing", "reasons": [f"missing: {', '.join(inp['missing'])}"], "oee": None}}
    res = oee.compute_oee(Fraction(str(inp["planned_min"])), Fraction(str(inp["running_min"])), Fraction(str(inp["ideal_cycle_min"])),
                          inp["total"], inp["good"])
    return {"inputs": inp, "result": res.as_dict()}


# ---- telemetry -------------------------------------------------------------------------------------
def _series(db: Session, ws_id: str, sensor_key: str, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    return [(t, v) for t, v in db.execute(select(m.Reading.ts, m.Reading.value).where(
        m.Reading.workspace_id == ws_id, m.Reading.sensor_key == sensor_key, m.Reading.ts >= start, m.Reading.ts < end).order_by(m.Reading.ts))]


def telemetry_report(db: Session, sc: Scope, include_series: bool = True) -> dict:
    sensors = list(db.execute(select(m.Sensor).where(m.Sensor.workspace_id == sc.ws_id, m.Sensor.equipment_key == sc.machine.key)
                              .order_by(m.Sensor.key)).scalars())
    start, end = sc.interval
    out = []
    for s in sensors:
        step = timedelta(seconds=s.sample_interval_s)
        pts = _series(db, sc.ws_id, s.key, start, end)
        values = telemetry.align(pts, start, end, s.sample_interval_s)
        gaps = telemetry.find_gaps([t for t, _ in pts], start, end, s.sample_interval_s)
        # time split: the baseline only ever sees samples before the shift under review
        hist = _series(db, sc.ws_id, s.key, start - timedelta(days=30), start)
        base = anomaly.train([v for _, v in hist])
        alarms = anomaly.detect(base, values) if base else []
        fixed = anomaly.detect_fixed(s.fixed_limit, values) if s.fixed_limit is not None else []

        def ev(a: anomaly.Alarm, step=step) -> dict:
            return {"start": (start + step * a.start_idx).isoformat(), "confirmed": (start + step * a.confirm_idx).isoformat(),
                    "end": (start + step * (a.end_idx + 1)).isoformat(), "peak": round(a.peak, 3), "method": a.method}

        item = {
            "key": s.key, "quantity": s.quantity, "unit": s.unit, "interval_s": s.sample_interval_s, "start": start.isoformat(),
            "samples": len(pts), "expected_samples": len(values), "fixed_limit": s.fixed_limit,
            "gaps": [{"start": g.start.isoformat(), "end": g.end.isoformat(), "minutes": g.minutes} for g in gaps],
            "anomalies": [ev(a) for a in alarms], "fixed_alarms": [ev(a) for a in fixed],
            "baseline": base.as_dict() if base else None,
            "baseline_status": "trained" if base else f"unavailable: fewer than {anomaly.MIN_TRAIN} samples before the shift",
            "train_until": start.isoformat(),
        }
        if include_series:
            item["values"] = values
        out.append(item)
    return {"machine": sc.machine.key, "shift": sc.shift.key, "start": start.isoformat(), "end": end.isoformat(), "sensors": out,
            "status": "ok" if sensors else "missing", "version": [telemetry.VERSION, anomaly.VERSION]}


# ---- planning --------------------------------------------------------------------------------------
def part_versions(db: Session, ws_id: str, sku: str) -> list[m.Part]:
    return list(db.execute(select(m.Part).where(m.Part.workspace_id == ws_id, m.Part.sku == sku).order_by(m.Part.id)).scalars())


def build_problem(db: Session, sc: Scope, part_override: m.Part | None = None, extra: list[solver.Candidate] | None = None) -> tuple[solver.Problem, dict]:
    if sc.machine.ideal_cycle_min is None:
        raise Missing(f"Machine {sc.machine.key} has no ideal cycle.")
    slots = list(db.execute(select(m.Slot).where(m.Slot.workspace_id == sc.ws_id, m.Slot.equipment_key == sc.machine.key,
                                                 m.Slot.start < sc.shift.end + timedelta(hours=12), m.Slot.end > sc.shift.start)
                            .order_by(m.Slot.start)).scalars())
    cands = [solver.Candidate(s.key, s.start, s.end) for s in slots] + (extra or [])
    sku = next((s.part_sku for s in slots if s.part_sku), "")
    qual = next((s.qualification for s in slots if s.qualification), "")
    deadline = next((s.deadline for s in slots if s.deadline), None)
    part: solver.PartReq | None = None
    versions: list[m.Part] = []
    if sku:
        versions = part_versions(db, sc.ws_id, sku)
        cur = part_override or (versions[-1] if versions else None)
        part = solver.PartReq(sku, True, cur.qty_required, cur.on_hand, cur.eta) if cur else solver.PartReq(sku, False)
    techs = list(db.execute(select(m.Technician).where(m.Technician.workspace_id == sc.ws_id).order_by(m.Technician.key)).scalars())
    wos = list(db.execute(select(m.WorkOrder).where(m.WorkOrder.workspace_id == sc.ws_id, m.WorkOrder.status.in_(("scheduled", "in-progress")),
                                                    m.WorkOrder.end > sc.shift.start, m.WorkOrder.start < sc.shift.end + timedelta(hours=12))).scalars())
    busy: dict[str, list] = {}
    for w in wos:
        if w.technician_key:
            busy.setdefault(w.technician_key, []).append((w.start, w.end))
    cms = list(db.execute(select(m.Commitment).where(m.Commitment.workspace_id == sc.ws_id, m.Commitment.equipment_key == sc.machine.key)
                          .order_by(m.Commitment.key)).scalars())
    qc = db.execute(select(m.QualityCount).where(m.QualityCount.workspace_id == sc.ws_id, m.QualityCount.equipment_key == sc.machine.key,
                                                 m.QualityCount.shift_key == sc.shift.key)).scalar_one_or_none()
    ratio = Fraction(qc.good, qc.total) if qc and qc.total else Fraction(1)
    brk = Fraction(str(sc.shift.planned_break_min))
    shift_stops = stops(db, sc)
    if brk >= Fraction(int((sc.shift.end - sc.shift.start).total_seconds()), 60):
        shift_stops = [sc.interval]  # nothing is planned in this shift, so nothing can be lost
    problem = solver.Problem(
        candidates=cands, shift=sc.interval, ideal_cycle_min=Fraction(str(sc.machine.ideal_cycle_min)), part=part, qualification=qual,
        technicians=[solver.TechWindow(t.key, t.qualification, t.start, t.end) for t in techs], busy=busy,
        asset_busy=[(w.start, w.end) for w in wos if w.equipment_key == sc.machine.key], stops=shift_stops,
        commitments=[solver.CommitmentReq(c.key, c.units_due, c.due_at) for c in cms], quality_ratio=ratio, deadline=deadline)
    meta = {"slots": slots, "versions": versions, "techs": techs, "commitments": cms, "sku": sku, "qualification": qual, "deadline": deadline}
    return problem, meta


def plan_report(db: Session, sc: Scope, redact: bool = False) -> dict:
    problem, meta = build_problem(db, sc)
    sol = solver.solve(problem)
    versions: list[m.Part] = meta["versions"]
    before = None
    if len(versions) > 1:
        prev_problem, _ = build_problem(db, sc, part_override=versions[-2])
        before = {v.key: v.as_dict() for v in solver.solve(prev_problem).verdicts}
    cur = versions[-1] if versions else None
    tech_alias = {t.key: f"Technician {i + 1}" for i, t in enumerate({t.key: t for t in meta["techs"]}.values())}
    verdicts = []
    for v in sol.verdicts:
        d = v.as_dict()
        d["label"] = f"{_hm(v.start)}–{_hm(v.end)}"
        d["technician_name"] = None
        if v.technician:
            name = next((t.name for t in meta["techs"] if t.key == v.technician), v.technician)
            d["technician_name"] = tech_alias[v.technician] if redact else name
        d["before"] = before.get(v.key) if before else None
        verdicts.append(d)
    part = None
    if meta["sku"]:
        part = {
            "sku": meta["sku"], "known": cur is not None, "name": cur.name if cur else None, "on_hand": cur.on_hand if cur else None,
            "qty_required": cur.qty_required if cur else None, "eta": cur.eta.isoformat() if cur and cur.eta else None,
            "previous_eta": versions[-2].eta.isoformat() if len(versions) > 1 and versions[-2].eta else None,
            "versions": len(versions), "batch_id": cur.batch_id if cur else None,
            "supplier": None if redact or not cur else cur.supplier, "unit_cost": None if redact or not cur else cur.unit_cost,
            "delayed": bool(len(versions) > 1 and cur and cur.eta and versions[-2].eta and cur.eta > versions[-2].eta),
        }
    return {
        "machine": sc.machine.key, "shift": {"key": sc.shift.key, "start": sc.shift.start.isoformat(), "end": sc.shift.end.isoformat()},
        "slots": verdicts, "recommended": sol.recommended, "part": part, "qualification": meta["qualification"],
        "deadline": meta["deadline"].isoformat() if meta["deadline"] else None,
        "stops": [{"start": a.isoformat(), "end": b.isoformat()} for a, b in problem.stops],
        "technicians": [{"key": t.key, "name": tech_alias[t.key] if redact else t.name, "qualification": t.qualification,
                         "start": t.start.isoformat(), "end": t.end.isoformat()} for t in meta["techs"]],
        "commitments": [{"key": c.key, "units_due": c.units_due, "due_at": c.due_at.isoformat(), "customer": None if redact else c.customer}
                        for c in meta["commitments"]],
        "ideal_cycle_min": sc.machine.ideal_cycle_min, "version": solver.VERSION,
    }


def evaluate_window(db: Session, sc: Scope, start: datetime, end: datetime) -> dict:
    problem, _ = build_problem(db, sc)
    v = solver.evaluate(problem, solver.Candidate("proposal", start, end))
    d = v.as_dict()
    d["label"] = f"{_hm(start)}–{_hm(end)}"
    return d


# ---- hashing ---------------------------------------------------------------------------------------
def input_hash(db: Session, sc: Scope) -> str:
    """Fingerprint of every stored input the plan and the OEE depend on. Approvals are bound to it."""
    problem, meta = build_problem(db, sc)
    tel = telemetry_report(db, sc, include_series=False)
    inp = oee_inputs(db, sc)
    payload = {
        "machine": sc.machine.key, "shift": [sc.shift.key, sc.shift.start, sc.shift.end, sc.shift.planned_break_min],
        "oee": {k: inp[k] for k in ("planned_min", "running_min", "ideal_cycle_min", "total", "good", "independent_counts")},
        "slots": [(c.key, c.start, c.end) for c in problem.candidates],
        "part": None if problem.part is None else [problem.part.sku, problem.part.known, problem.part.qty_required, problem.part.on_hand, problem.part.eta],
        "techs": [(t.key, t.qualification, t.start, t.end) for t in problem.technicians],
        "busy": sorted((k, v) for k, v in problem.busy.items()), "asset_busy": problem.asset_busy, "stops": problem.stops,
        "commitments": [(c.key, c.units_due, c.due_at) for c in problem.commitments], "deadline": problem.deadline,
        "qualification": problem.qualification,
        "telemetry": [(s["key"], s["samples"], s["gaps"], s["anomalies"]) for s in tel["sensors"]],
    }
    return hashlib.sha256(json.dumps(payload, default=str, sort_keys=True).encode()).hexdigest()
