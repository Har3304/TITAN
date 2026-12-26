"""Durable pipeline runs: checkpointed steps, sequenced events, cancel, step-through, resume."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from . import analysis, drafts
from . import models as m
from .agents.tools import ROLES, StopCondition, Toolbox
from .config import get_settings
from .db import new_session

STEPS = ["monitor", "diagnostic", "planner", "quality_reviewer"]
TERMINAL = {"completed", "failed", "cancelled"}
_active: set[str] = set()
_lock = threading.Lock()
crash_after_step: str | None = None  # test hook: simulate a process death after a checkpoint


class SimulatedCrash(Exception):
    pass


def emit(db: Session, run: m.Run, type_: str, payload: dict | None = None) -> None:
    db.flush()  # parents first: the mappers declare no relationships, so insert order is explicit
    last = db.execute(select(func.max(m.RunEvent.seq)).where(m.RunEvent.run_id == run.id)).scalar() or 0
    db.add(m.RunEvent(workspace_id=run.workspace_id, run_id=run.id, seq=last + 1, type=type_, payload=payload or {}))
    db.flush()
    run.updated_at = m.now()


def _hm(iso: str) -> str:
    return iso[11:16]


# ---- step implementations ------------------------------------------------------------------------
def step_monitor(tb: Toolbox, prior: dict) -> dict:
    f_gap, gaps = tb.call("monitor", "list_telemetry_gaps", None, "Find intervals with no sensor data before judging any signal.")
    f_an, an = tb.call("monitor", "detect_anomalies", None, "Score only present samples against the baseline trained before this shift.")
    if not gaps["sensors"]:
        return {"status": "blocked", "reason": "This machine has no sensors.", "gaps": [], "anomalies": [], "evidence": [f_gap, f_an]}
    g = [{"type": "missing_telemetry", "sensor": s["sensor"], **x, "evidence": f_gap} for s in gaps["sensors"] for x in s["gaps"]]
    a = [{"type": "anomaly", "sensor": s["sensor"], "unit": s["unit"], **x, "evidence": f_an} for s in an["sensors"] for x in s["anomalies"]]
    overlap = any(x["sensor"] == y["sensor"] and x["start"] < y["end"] and y["start"] < x["end"] for x in a for y in g)
    notes = [f"{s['sensor']}: {s['baseline_status']}" for s in an["sensors"] if s["baseline_status"] != "trained"]
    fixed = sum(len(s["fixed_threshold_alarms"]) for s in an["sensors"])
    return {"status": "partial" if notes else "ok", "gaps": g, "anomalies": a, "fixed_threshold_alarms": fixed, "notes": notes,
            "anomaly_inside_gap": overlap, "evidence": [f_gap, f_an],
            "summary": f"{len(g)} telemetry gap(s), {len(a)} anomaly window(s); kept separate" + (f". Baseline {notes[0]}" if notes else "")}


def step_diagnostic(tb: Toolbox, prior: dict) -> dict:
    mon = prior.get("monitor", {})
    findings, refs = [], []
    s0, s1 = tb.scope.interval
    for a in mon.get("anomalies", [])[:3]:
        onset = datetime.fromisoformat(a["start"])
        before = (max(s0, onset - timedelta(minutes=30)), onset)
        after = (onset, min(s1, onset + timedelta(minutes=30)))
        if before[1] <= before[0] or after[1] <= after[0]:
            continue
        fb, b = tb.call("diagnostic", "get_sensor_window", {"sensor_key": a["sensor"], "start": before[0].isoformat(), "end": before[1].isoformat()},
                        f"Reference window before the anomaly on {a['sensor']}.")
        fa, aft = tb.call("diagnostic", "get_sensor_window", {"sensor_key": a["sensor"], "start": after[0].isoformat(), "end": after[1].isoformat()},
                          f"Window from the anomaly onset on {a['sensor']}.")
        refs += [fb, fa]
        if "mean" in b and "mean" in aft:
            text = (f"{a['sensor']} averaged {aft['mean']} {aft['unit']} from {_hm(aft['start'])} to {_hm(aft['end'])}, "
                    f"against {b['mean']} {b['unit']} in the 30 minutes before ({b['missing_samples']} sample(s) missing there).")
        else:
            text = f"{a['sensor']}: not enough samples around {_hm(a['start'])} to compare windows."
        findings.append({"sensor": a["sensor"], "statement": text, "evidence": [a["evidence"], fb, fa]})
    fw, wo = tb.call("diagnostic", "get_recent_work_orders", {"days": 30}, "List recent work on this machine for context.")
    refs.append(fw)
    return {"status": "ok", "findings": findings, "recent_work": wo["work_orders"], "evidence": refs,
            "boundary": "Context only: no cause is asserted, no remaining-life estimate and no repair instruction is given.",
            "summary": f"{len(findings)} finding(s) with cited windows, {len(wo['work_orders'])} recent work order(s)"}


def step_planner(tb: Toolbox, prior: dict) -> dict:
    try:
        fp, part = tb.call("planner", "get_part_status", None, "Check the required spare: stock and arrival.")
        ft, _ = tb.call("planner", "get_technician_availability", None, "Check who is qualified and free.")
        fc, cm = tb.call("planner", "get_commitments", None, "Check production commitments the inspection must not break.")
        fs, _ = tb.call("planner", "evaluate_slots", None, "Run the constraint check on every candidate window.")
    except analysis.Missing as exc:
        return {"status": "blocked", "reason": str(exc), "slots": [], "recommended": None, "evidence": []}
    rep = analysis.plan_report(tb.db, tb.scope)
    feas = [s["key"] for s in rep["slots"] if s["feasible"]]
    rec = None
    if rep["recommended"]:
        rec = tb.fact("suggested", "recommended_window", tb.scope.machine.key, {"slot": rep["recommended"], "rule": "least planned output lost, then earliest"},
                      {"function": "titan.domain.solver.solve", "inputs": [fs]})
    status = "ok" if rep["slots"] else "blocked"
    return {"status": status, "reason": None if rep["slots"] else "No candidate windows. Add or import slots.",
            "slots": rep["slots"], "recommended": rep["recommended"], "feasible": feas, "part": rep["part"], "commitments": cm["commitments"],
            "evidence": [x for x in [fp, ft, fc, fs, rec] if x],
            "summary": f"{len(feas)} of {len(rep['slots'])} window(s) feasible" + (f"; recommended {rep['recommended']}" if rep["recommended"] else "")}


def step_quality(tb: Toolbox, prior: dict) -> dict:
    fo, rep = tb.call("quality_reviewer", "get_oee", None, "Compute OEE from stored shift, state and count records.")
    fv, ver = tb.call("quality_reviewer", "verify_oee", None, "Cross-check with good units x ideal cycle / planned time.")
    out = {"status": "ok", "oee": rep["result"], "inputs": rep["inputs"], "verify": ver, "evidence": [fo, fv], "draft_id": None}
    plan = prior.get("planner", {})
    if plan.get("status") != "ok":
        out["summary"] = "OEE checked; no draft because planning is blocked"
        return out
    steps = {**prior, "quality_reviewer": out}
    ev = {k: v.get("evidence", []) for k, v in steps.items()}
    tb.db.execute(update(m.Draft).where(m.Draft.workspace_id == tb.run.workspace_id, m.Draft.equipment_key == tb.scope.machine.key,
                                        m.Draft.shift_key == tb.scope.shift.key, m.Draft.status == "draft").values(status="stale"))
    d = m.Draft(id=m.uid(), workspace_id=tb.run.workspace_id, run_id=tb.run.id, created_by=tb.run.created_by, equipment_key=tb.scope.machine.key,
                shift_key=tb.scope.shift.key, slot_key=plan.get("recommended"), body=drafts.build_body(tb.scope, steps, ev), input_hash=tb.run.input_hash)
    tb.db.add(d)
    fid = tb.fact("suggested", "draft_inspection_request", tb.scope.machine.key, {"draft_id": d.id, "window": plan.get("recommended")},
                  {"function": "titan.runs.step_quality", "inputs": ev["planner"] + [fo, fv]})
    tb.trace("quality_reviewer", "fixed-workflow", "Prepare a draft inspection request for a qualified operator. Drafting only: no approval, no actuation.",
             tool="create_draft", params={"window": plan.get("recommended")}, result={"draft": d.id, "status": "draft"}, refs=[fid])
    out["draft_id"] = d.id
    out["evidence"].append(fid)
    o = rep["result"]
    out["summary"] = (f"OEE {o['oee']['pct']} %, cross-check {'agrees' if ver.get('agree') else 'n/a'}" if o["status"] == "ok" else f"OEE {o['status']}") + "; draft prepared"
    return out


STEP_FUNCS = {"monitor": step_monitor, "diagnostic": step_diagnostic, "planner": step_planner, "quality_reviewer": step_quality}


# ---- lifecycle -------------------------------------------------------------------------------------
def create_run(db: Session, ws: m.Workspace, user_id: str, machine_key: str | None, shift_key: str | None, step_mode: bool = False,
               replay_of: str | None = None) -> m.Run:
    params = {"machine": machine_key, "shift": shift_key}
    ihash = ""
    try:
        sc = analysis.resolve_scope(db, ws.id, machine_key, shift_key)
        params = {"machine": sc.machine.key, "shift": sc.shift.key}
        ihash = analysis.input_hash(db, sc)
    except analysis.Missing:
        pass
    run = m.Run(id=m.uid(), workspace_id=ws.id, created_by=user_id, kind="pipeline", mode=ws.mode, step_mode=step_mode, params=params,
                input_hash=ihash, replay_of=replay_of)
    db.add(run)
    emit(db, run, "run.queued", {"params": params, "mode": ws.mode, "step_mode": step_mode})
    return run


def execute_run(run_id: str) -> None:
    with _lock:
        if run_id in _active:
            return
        _active.add(run_id)
    db = new_session()
    try:
        _execute(db, run_id)
    except SimulatedCrash:
        db.rollback()
    finally:
        db.close()
        with _lock:
            _active.discard(run_id)


def _fail(db: Session, run_id: str, msg: str) -> None:
    db.rollback()
    run = db.get(m.Run, run_id)
    if run is None:
        return
    run.status, run.error = "failed", msg[:500]
    emit(db, run, "run.failed", {"error": run.error})
    db.commit()


def _execute(db: Session, run_id: str) -> None:
    run = db.get(m.Run, run_id)
    if run is None or run.status in TERMINAL:
        return
    resumed = run.status in ("paused", "interrupted")
    run.status = "running"
    emit(db, run, "run.resumed" if resumed else "run.started", {})
    db.commit()
    try:
        scope = analysis.resolve_scope(db, run.workspace_id, run.params.get("machine"), run.params.get("shift"))
    except analysis.Missing as exc:
        _fail(db, run_id, str(exc))
        return
    done = {s.name: s for s in db.execute(select(m.RunStep).where(m.RunStep.run_id == run.id)).scalars()}
    prior = {k: (v.output or {}) for k, v in done.items()}
    for i, name in enumerate(STEPS):
        if name in done:
            continue
        db.refresh(run)
        if run.cancel_requested:
            run.status = "cancelled"
            emit(db, run, "run.cancelled", {"before_step": name})
            db.commit()
            return
        emit(db, run, "step.started", {"step": name, "role": name, "purpose": ROLES[name].purpose})
        db.commit()
        t0 = time.perf_counter()
        seq = db.execute(select(func.max(m.Trace.seq)).where(m.Trace.run_id == run.id)).scalar() or 0
        tb = Toolbox(db, run, scope, seq=seq)
        try:
            out = STEP_FUNCS[name](tb, prior)
        except StopCondition as exc:
            out = {"status": "blocked", "reason": str(exc), "evidence": []}
        except Exception as exc:  # a step never half-commits: roll back and fail the run visibly
            _fail(db, run_id, f"step '{name}' failed: {type(exc).__name__}: {exc}")
            return
        ms = (time.perf_counter() - t0) * 1000
        db.add(m.RunStep(workspace_id=run.workspace_id, run_id=run.id, name=name, seq=i + 1, status="completed", output=out, duration_ms=round(ms, 2)))
        for etype, payload in tb.events:
            emit(db, run, etype, {"step": name, **payload})
        emit(db, run, "step.completed", {"step": name, "status": out.get("status"), "summary": out.get("summary") or out.get("reason"), "ms": round(ms, 2)})
        prior[name] = out
        db.commit()  # checkpoint: step output, evidence, trace and events land together
        if crash_after_step == name:
            raise SimulatedCrash(name)
        if run.step_mode and i < len(STEPS) - 1:
            run.status = "paused"
            emit(db, run, "run.paused", {"next": STEPS[i + 1]})
            db.commit()
            return
    statuses = [prior[s].get("status") for s in STEPS]
    plan, qr = prior["planner"], prior["quality_reviewer"]
    run.result = {
        "state": "complete" if all(s == "ok" for s in statuses) else "partial",
        "steps": {s: prior[s].get("status") for s in STEPS},
        "blocked": [{"step": s, "reason": prior[s].get("reason")} for s in STEPS if prior[s].get("status") == "blocked"],
        "feasible": plan.get("feasible", []), "removed": [s["key"] for s in plan.get("slots", []) if not s["feasible"]],
        "recommended": plan.get("recommended"), "draft_id": qr.get("draft_id"),
        "oee": qr.get("oee"), "gaps": len(prior["monitor"].get("gaps", [])), "anomalies": len(prior["monitor"].get("anomalies", [])),
    }
    run.status = "completed"
    emit(db, run, "run.completed", {"state": run.result["state"], "recommended": run.result["recommended"], "draft_id": run.result["draft_id"]})
    db.commit()


def launch(run_id: str) -> None:
    if get_settings().sync_runs:
        execute_run(run_id)
    else:
        threading.Thread(target=execute_run, args=(run_id,), daemon=True, name=f"run-{run_id[:8]}").start()


def recover_interrupted() -> int:
    """At start-up: runs left 'running' by a dead process become 'interrupted' and can be resumed."""
    db = new_session()
    try:
        rows = list(db.execute(select(m.Run).where(m.Run.status.in_(("running", "queued")), m.Run.kind == "pipeline")).scalars())
        for r in rows:
            if r.id in _active:
                continue
            r.status = "interrupted"
            emit(db, r, "run.interrupted", {"reason": "the server stopped while this run was in progress"})
        db.commit()
        return len(rows)
    finally:
        db.close()
