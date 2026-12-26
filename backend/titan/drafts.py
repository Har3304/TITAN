"""Draft inspection requests, review binding and staleness. A draft is a proposal, never a command."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analysis
from . import models as m
from .config import get_settings
from .models import utcnow

BOUNDARY = ("Proposed inspection request for human review. Decision support only: TITAN does not control equipment, "
            "does not override safeguards and gives no repair procedure or remaining-life estimate.")
SENSITIVE_KEYS = {"technician_name", "supplier", "unit_cost", "customer", "email", "reviewer_name", "created_by_name"}


def redact_value(v):
    """Removes sensitive detail from any JSON-like value. Applied at the API boundary."""
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if k in SENSITIVE_KEYS or (k == "name" and "qualification" in v):
                out[k] = None if x is None else "[hidden]"
            else:
                out[k] = redact_value(x)
        return out
    if isinstance(v, list):
        return [redact_value(x) for x in v]
    return v


def build_body(scope: analysis.Scope, steps: dict[str, dict], evidence: dict[str, list[str]]) -> dict:
    plan = steps.get("planner", {})
    mon = steps.get("monitor", {})
    slots = plan.get("slots", [])
    chosen = next((s for s in slots if s["key"] == plan.get("recommended")), None)
    return {
        "title": f"Inspection request: {scope.machine.name}",
        "machine": {"key": scope.machine.key, "name": scope.machine.name}, "shift": scope.shift.key,
        "window": None if chosen is None else {"key": chosen["key"], "start": chosen["start"], "end": chosen["end"], "label": chosen["label"],
                                                "technician": chosen["technician"], "technician_name": chosen["technician_name"],
                                                "lost_units": chosen["lost_units"], "lost_minutes": chosen["lost_minutes"]},
        "removed_windows": [{"key": s["key"], "label": s["label"], "reasons": [v["message"] for v in s["violations"]]} for s in slots if not s["feasible"]],
        "missing_telemetry": mon.get("gaps", []), "anomalies": mon.get("anomalies", []),
        "findings": steps.get("diagnostic", {}).get("findings", []),
        "part": plan.get("part"), "commitments": plan.get("commitments", []),
        "oee": steps.get("quality_reviewer", {}).get("oee"), "oee_check": steps.get("quality_reviewer", {}).get("verify"),
        "evidence": evidence, "boundary": BOUNDARY,
    }


def refresh(db: Session, d: m.Draft) -> dict:
    """Re-derives the draft's standing from current data. Invalidates approvals whose inputs changed
    or that expired. Returns flags for the response."""
    flags: dict[str, Any] = {"outdated": False, "window_feasible": None, "current_hash": None}
    try:
        sc = analysis.resolve_scope(db, d.workspace_id, d.equipment_key, d.shift_key)
        cur = analysis.input_hash(db, sc)
        if d.slot_key:
            rep = analysis.plan_report(db, sc)
            flags["window_feasible"] = any(s["key"] == d.slot_key and s["feasible"] for s in rep["slots"])
    except analysis.Missing:
        cur = "missing"
    flags["current_hash"] = cur
    changed = cur != d.input_hash
    flags["outdated"] = changed
    nowt = utcnow()
    for a in db.execute(select(m.Approval).where(m.Approval.draft_id == d.id, m.Approval.invalidated_at.is_(None))).scalars():
        if a.input_hash != cur:
            a.invalidated_at, a.invalid_reason = nowt, "inputs changed after the decision"
        elif a.expires_at < nowt:
            a.invalidated_at, a.invalid_reason = nowt, "approval expired"
    if d.status in ("submitted", "approved") and changed:
        d.status = "stale"
    if d.status == "approved":
        live = db.execute(select(m.Approval).where(m.Approval.draft_id == d.id, m.Approval.decision == "approved",
                                                   m.Approval.invalidated_at.is_(None))).first()
        if live is None:
            d.status = "stale"
    return flags


def submit(db: Session, d: m.Draft, flags: dict) -> None:
    if d.status != "draft":
        raise ValueError(f"only a draft can be submitted (this one is {d.status})")
    if flags["outdated"]:
        raise ValueError("the data changed since this draft was prepared; run the analysis again")
    if not d.slot_key or not flags["window_feasible"]:
        raise ValueError("the draft has no feasible window")
    d.status = "submitted"
    d.updated_at = m.now()


def review(db: Session, d: m.Draft, reviewer: m.User, decision: str, note: str, flags: dict) -> m.Approval:
    if d.status != "submitted":
        raise ValueError(f"only a submitted request can be reviewed (this one is {d.status})")
    if reviewer.id == d.created_by:
        raise ValueError("the author cannot review their own request")
    if decision == "approved" and not flags["window_feasible"]:
        raise ValueError("the window is no longer feasible")
    a = m.Approval(workspace_id=d.workspace_id, draft_id=d.id, action="approve_inspection_request", reviewer_id=reviewer.id, decision=decision,
                   input_hash=d.input_hash, note=note[:1000], expires_at=utcnow() + timedelta(hours=get_settings().approval_hours))
    db.add(a)
    d.status = decision
    d.updated_at = m.now()
    return a


def serialise(db: Session, d: m.Draft, flags: dict, redact: bool) -> dict:
    approvals = []
    for a in db.execute(select(m.Approval).where(m.Approval.draft_id == d.id).order_by(m.Approval.created_at)).scalars():
        u = db.get(m.User, a.reviewer_id)
        approvals.append({"id": a.id, "action": a.action, "decision": a.decision, "reviewer_name": u.display_name if u else "?", "note": a.note,
                          "input_hash": a.input_hash[:12], "created_at": a.created_at.isoformat(timespec="seconds"), "expires_at": a.expires_at.isoformat(timespec="seconds"),
                          "valid": a.invalidated_at is None, "invalid_reason": a.invalid_reason or None})
    author = db.get(m.User, d.created_by)
    out = {"id": d.id, "run_id": d.run_id, "status": d.status, "machine": d.equipment_key, "shift": d.shift_key, "slot_key": d.slot_key,
           "notes": d.notes, "body": d.body, "input_hash": d.input_hash[:12], "created_by_name": author.display_name if author else "?",
           "created_at": d.created_at.isoformat(timespec="seconds"), "updated_at": d.updated_at.isoformat(timespec="seconds"), "approvals": approvals,
           "outdated": flags["outdated"], "window_feasible": flags["window_feasible"], "redacted": redact,
           "label": "PROPOSED" if d.status != "approved" else "PROPOSED · approved for scheduling by a qualified operator"}
    return redact_value(out) if redact else out
