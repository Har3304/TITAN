"""Typed, read-only tools and the role allowlists.

A tool never receives a workspace, machine or shift from its caller: the scope is fixed by the
run, so neither a model nor imported text can point a tool at another tenant's data.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import analysis
from .. import models as m


class StopCondition(Exception):
    pass


class ToolDenied(Exception):
    pass


class NoArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WindowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sensor_key: str = Field(max_length=60, pattern=r"^[A-Za-z0-9_.\-]+$")
    start: datetime
    end: datetime


class DaysArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: int = Field(30, ge=1, le=365)


@dataclass
class ToolCtx:
    db: Session
    scope: analysis.Scope
    redact: bool


def t_get_oee(c: ToolCtx, a: NoArgs) -> dict:
    return analysis.oee_report(c.db, c.scope)


def t_verify_oee(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.oee_report(c.db, c.scope)
    res, inp = rep["result"], rep["inputs"]
    out = {"status": res["status"], "reasons": res.get("reasons", []), "independent_counts": inp.get("independent_counts")}
    if res["status"] == "ok":
        out.update(factor_product_pct=res["oee"]["pct"], identity_pct=res["identity"]["pct"], agree=res["cross_check_ok"],
                   identity="good units x ideal cycle / planned time",
                   note=None if inp.get("independent_counts") else "counts are not from an independent counter; treat quality as unverified")
    return out


def t_gaps(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.telemetry_report(c.db, c.scope, include_series=False)
    return {"classification": "missing telemetry (no data: says nothing about the machine)",
            "sensors": [{"sensor": s["key"], "gaps": s["gaps"], "samples": s["samples"], "expected_samples": s["expected_samples"]}
                        for s in rep["sensors"]]}


def t_anomalies(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.telemetry_report(c.db, c.scope, include_series=False)
    return {"classification": "statistical anomaly on present samples (missing samples are never scored)",
            "sensors": [{"sensor": s["key"], "unit": s["unit"], "anomalies": s["anomalies"], "fixed_threshold_alarms": s["fixed_alarms"],
                         "fixed_limit": s["fixed_limit"], "baseline_status": s["baseline_status"], "train_until": s["train_until"]}
                        for s in rep["sensors"]]}


def t_window(c: ToolCtx, a: WindowArgs) -> dict:
    if a.end <= a.start or a.end - a.start > timedelta(hours=4):
        raise ValueError("window must be between 1 minute and 4 hours")
    s = c.db.execute(select(m.Sensor).where(m.Sensor.workspace_id == c.scope.ws_id, m.Sensor.key == a.sensor_key)).scalar_one_or_none()
    if s is None:
        raise ValueError(f"unknown sensor '{a.sensor_key}'")
    vals = [v for _, v in analysis._series(c.db, c.scope.ws_id, s.key, a.start, a.end)]
    expected = int((a.end - a.start).total_seconds() // s.sample_interval_s)
    out = {"sensor": s.key, "unit": s.unit, "start": a.start.isoformat(), "end": a.end.isoformat(), "samples": len(vals),
           "missing_samples": max(0, expected - len(vals))}
    if vals:
        out.update(mean=round(sum(vals) / len(vals), 3), min=round(min(vals), 3), max=round(max(vals), 3))
    return out


def t_work_orders(c: ToolCtx, a: DaysArgs) -> dict:
    since = c.scope.shift.start - timedelta(days=a.days)
    rows = c.db.execute(select(m.WorkOrder).where(m.WorkOrder.workspace_id == c.scope.ws_id, m.WorkOrder.equipment_key == c.scope.machine.key,
                                                  m.WorkOrder.start >= since).order_by(m.WorkOrder.start.desc()).limit(10)).scalars()
    return {"machine": c.scope.machine.key, "since": since.isoformat(),
            "work_orders": [{"key": w.key, "kind": w.kind, "status": w.status, "start": w.start.isoformat(), "summary": w.summary[:200]} for w in rows]}


def t_part(c: ToolCtx, a: NoArgs) -> dict:
    return {"part": analysis.plan_report(c.db, c.scope, redact=c.redact)["part"]}


def t_techs(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.plan_report(c.db, c.scope, redact=c.redact)
    return {"required_qualification": rep["qualification"], "technicians": rep["technicians"]}


def t_commitments(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.plan_report(c.db, c.scope, redact=c.redact)
    return {"commitments": rep["commitments"], "ideal_cycle_min": rep["ideal_cycle_min"]}


def t_slots(c: ToolCtx, a: NoArgs) -> dict:
    rep = analysis.plan_report(c.db, c.scope, redact=c.redact)
    return {"recommended": rep["recommended"], "deadline": rep["deadline"],
            "slots": [{"key": s["key"], "window": s["label"], "feasible": s["feasible"], "lost_units": s["lost_units"],
                       "technician_name": s["technician_name"], "violations": [{"code": v["code"], "message": v["message"]} for v in s["violations"]],
                       "feasible_before_change": None if s["before"] is None else s["before"]["feasible"]} for s in rep["slots"]]}


@dataclass(frozen=True)
class Tool:
    name: str
    args: type[BaseModel]
    fn: Callable[[ToolCtx, Any], dict]
    kind: str  # fact kind produced
    description: str


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("get_oee", NoArgs, t_get_oee, "calculated", "OEE factors and inputs for the selected machine and shift."),
    Tool("verify_oee", NoArgs, t_verify_oee, "calculated", "Independent cross-check of OEE: good x ideal cycle / planned time."),
    Tool("list_telemetry_gaps", NoArgs, t_gaps, "calculated", "Intervals with missing sensor data."),
    Tool("detect_anomalies", NoArgs, t_anomalies, "suggested", "Anomaly windows from the time-split baseline, plus fixed-threshold alarms."),
    Tool("get_sensor_window", WindowArgs, t_window, "calculated", "Summary statistics of one sensor in a window (max 4 h). args: sensor_key, start, end (ISO)."),
    Tool("get_recent_work_orders", DaysArgs, t_work_orders, "observed", "Recent work orders on the selected machine. args: days."),
    Tool("get_part_status", NoArgs, t_part, "observed", "Stock and arrival time of the required spare, including the previous arrival time if it changed."),
    Tool("get_technician_availability", NoArgs, t_techs, "observed", "Technician windows and the qualification the inspection needs."),
    Tool("get_commitments", NoArgs, t_commitments, "observed", "Production commitments for the selected machine."),
    Tool("evaluate_slots", NoArgs, t_slots, "calculated", "Constraint check of every candidate inspection window, with reasons."),
]}


@dataclass(frozen=True)
class Role:
    name: str
    purpose: str
    tools: frozenset[str]
    max_calls: int
    stop: str


ROLES: dict[str, Role] = {r.name: r for r in [
    Role("monitor", "Separate missing telemetry from anomalies.", frozenset({"list_telemetry_gaps", "detect_anomalies"}), 4,
         "Stops after both classifications are produced, or when the machine has no sensors."),
    Role("diagnostic", "Cite sensor windows and recent work for each anomaly.", frozenset({"get_sensor_window", "get_recent_work_orders"}), 10,
         "Stops after at most three anomalies; never estimates remaining life or prescribes a repair."),
    Role("planner", "Check resources and deadlines for each candidate window.",
         frozenset({"get_part_status", "get_technician_availability", "get_commitments", "evaluate_slots"}), 6,
         "Stops when every candidate has a verdict; an unknown part or missing cycle time ends the step as 'blocked'."),
    Role("quality_reviewer", "Verify OEE and prepare a draft inspection request for a qualified operator.",
         frozenset({"get_oee", "verify_oee"}), 4, "Stops after the cross-check; drafts only, never approves and never actuates."),
    Role("investigator", "Answer a question with evidence.", frozenset(TOOLS), 8, "Stops at the tool budget, on cancel, or when a final answer is verified."),
]}


@dataclass
class Toolbox:
    """Executes tools for a run: allowlist, argument validation, budget, trace and evidence records."""

    db: Session
    run: m.Run
    scope: analysis.Scope
    redact: bool = False
    seq: int = 0
    calls: dict[str, int] = field(default_factory=dict)
    events: list[tuple[str, dict]] = field(default_factory=list)
    evidence: dict[str, dict] = field(default_factory=dict)  # fact id -> result

    def trace(self, role: str, label: str, decision: str, tool: str = "", params: dict | None = None, result: dict | None = None,
              refs: list[str] | None = None, ms: float = 0.0, cost: dict | None = None) -> None:
        self.seq += 1
        self.db.add(m.Trace(workspace_id=self.run.workspace_id, run_id=self.run.id, seq=self.seq, role=role, label=label, decision=decision[:400],
                            tool=tool, params=params or {}, result=result or {}, evidence_refs=refs or [], duration_ms=round(ms, 2),
                            cost=cost or {"usd": 0, "tokens": 0, "note": "deterministic function, no model call"}))

    def fact(self, kind: str, type_: str, subject: str, value: dict, source: dict, sensitive: bool = False) -> str:
        f = m.Fact(id=m.uid(), workspace_id=self.run.workspace_id, run_id=self.run.id, kind=kind, type=type_, subject=subject, value=value,
                   source=source, sensitive=sensitive)
        self.db.add(f)
        return f.id

    def call(self, role: str, tool: str, args: dict | None, decision: str, label: str = "fixed-workflow") -> tuple[str, dict]:
        r = ROLES[role]
        if tool not in TOOLS or tool not in r.tools:
            self.trace(role, label, f"DENIED: {decision}", tool=tool[:40], result={"error": "tool not permitted for this role"})
            raise ToolDenied(f"role '{role}' may not call '{tool}'")
        self.calls[role] = self.calls.get(role, 0) + 1
        if self.calls[role] > r.max_calls:
            raise StopCondition(f"role '{role}' reached its tool budget of {r.max_calls}")
        t = TOOLS[tool]
        try:
            parsed = t.args.model_validate(args or {})
        except ValidationError as exc:
            msg = "; ".join(e["msg"] for e in exc.errors())[:200]
            self.trace(role, label, decision, tool=tool, params={"rejected": True}, result={"error": f"invalid arguments: {msg}"})
            raise ValueError(f"invalid arguments for {tool}: {msg}") from None
        t0 = time.perf_counter()
        result = t.fn(ToolCtx(self.db, self.scope, self.redact), parsed)
        ms = (time.perf_counter() - t0) * 1000
        clean = parsed.model_dump(mode="json")
        fid = self.fact(t.kind, tool, self.scope.machine.key, result,
                        {"function": f"titan.agents.tools.{t.fn.__name__}", "args": clean, "shift": self.scope.shift.key, "role": role})
        self.evidence[fid] = result
        self.trace(role, label, decision, tool=tool, params=clean, result=_summary(result), refs=[fid], ms=ms)
        self.events.append(("tool.called", {"role": role, "tool": tool, "evidence": fid, "ms": round(ms, 2)}))
        return fid, result


def _summary(result: dict) -> dict:
    """A short, bounded description for the trace. Full values live in the evidence record."""
    out: dict = {}
    for k, v in result.items():
        if isinstance(v, list):
            out[k] = f"{len(v)} item(s)"
        elif isinstance(v, dict):
            out[k] = "{...}"
        else:
            out[k] = v if not isinstance(v, str) else v[:120]
    return out
