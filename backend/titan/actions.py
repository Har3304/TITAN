"""Proposed changes with a diff preview. Nothing here changes data until a permitted human applies it,
except allowlisted, reversible internal steps under the bounded-automation policy."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import analysis, drafts, ingest
from . import models as m

ALLOWED_KINDS = {"set_part_eta", "select_slot", "add_slot"}
AUTO_ELIGIBLE = {"select_slot"}  # reversible and internal; never approvals, exports or data edits
DEFAULT_POLICY = {"auto_apply": ["select_slot"], "allow_model_data": False}


def _hm(v) -> str:
    return "none" if not v else str(v)[11:16]


def _scope_hash(db: Session, ws_id: str) -> str:
    try:
        return analysis.input_hash(db, analysis.resolve_scope(db, ws_id))
    except analysis.Missing:
        return "missing"


def propose(db: Session, ws: m.Workspace, user_id: str, origin: str, kind: str, payload: dict) -> m.PendingAction:
    if kind not in ALLOWED_KINDS:
        raise ValueError(f"'{kind}' is not an allowed action")
    diff: list[dict] = []
    if kind == "set_part_eta":
        sku, eta = str(payload.get("sku", "")), datetime.fromisoformat(str(payload["eta"]))
        versions = analysis.part_versions(db, ws.id, sku)
        if not versions:
            raise ValueError(f"part '{sku}' is not in inventory data")
        cur = versions[-1]
        payload = {"sku": sku, "eta": eta.isoformat()}
        diff = [{"record": f"part {sku}", "field": "arrival", "from": _hm(cur.eta and cur.eta.isoformat()), "to": _hm(eta.isoformat())}]
        try:
            sc = analysis.resolve_scope(db, ws.id)
            now_rep = {s["key"]: s["feasible"] for s in analysis.plan_report(db, sc)["slots"]}
            prob, _ = analysis.build_problem(db, sc, part_override=m.Part(sku=sku, qty_required=cur.qty_required, on_hand=cur.on_hand, eta=eta))
            from .domain import solver

            for v in solver.solve(prob).verdicts:
                if now_rep.get(v.key) != v.feasible:
                    diff.append({"record": f"window {v.key}", "field": "feasible", "from": "yes" if now_rep.get(v.key) else "no", "to": "yes" if v.feasible else "no"})
        except analysis.Missing:
            pass
    elif kind == "select_slot":
        d = db.execute(select(m.Draft).where(m.Draft.workspace_id == ws.id, m.Draft.id == str(payload.get("draft_id", "")))).scalar_one_or_none()
        if d is None:
            raise ValueError("draft not found")
        key = str(payload.get("slot_key", ""))
        rep = analysis.plan_report(db, analysis.resolve_scope(db, ws.id, d.equipment_key, d.shift_key))
        slot = next((s for s in rep["slots"] if s["key"] == key), None)
        if slot is None:
            raise ValueError(f"window '{key}' does not exist")
        if not slot["feasible"]:
            raise ValueError(f"window '{key}' is not feasible: {slot['violations'][0]['message']}")
        payload = {"draft_id": d.id, "slot_key": key}
        diff = [{"record": "draft", "field": "window", "from": d.slot_key or "none", "to": key}]
    elif kind == "add_slot":
        s, e = datetime.fromisoformat(str(payload["start"])), datetime.fromisoformat(str(payload["end"]))
        sc = analysis.resolve_scope(db, ws.id, payload.get("machine"))
        ev = analysis.evaluate_window(db, sc, s, e)
        payload = {"machine": sc.machine.key, "start": s.isoformat(), "end": e.isoformat()}
        diff = [{"record": "candidate windows", "field": "add", "from": "", "to": f"{ev['label']} ({'feasible' if ev['feasible'] else 'not feasible'})"}]
    a = m.PendingAction(id=m.uid(), workspace_id=ws.id, created_by=user_id, origin=origin, kind=kind, payload=payload, diff=diff,
                        input_hash=_scope_hash(db, ws.id))
    db.add(a)
    db.flush()
    return a


def apply(db: Session, ws: m.Workspace, user_id: str, a: m.PendingAction) -> None:
    if a.status != "proposed":
        raise ValueError(f"this action is {a.status}")
    if a.input_hash != _scope_hash(db, ws.id):
        a.status = "stale"
        raise ValueError("the data changed after this was proposed; ask again to get a fresh preview")
    p = a.payload
    if a.kind == "set_part_eta":
        cur = analysis.part_versions(db, ws.id, p["sku"])[-1]
        row = {"sku": cur.sku, "name": cur.name, "equipment_key": cur.equipment_key, "qty_required": cur.qty_required, "on_hand": cur.on_hand,
               "eta": p["eta"], "supplier": cur.supplier, "unit_cost": cur.unit_cost}
        b = ingest.ingest_rows(db, ws.id, user_id, "parts", [row], source="manual-edit", filename=f"assumption_{cur.sku}_eta.json")
        a.undo = {"revert_batch": b.id}
    elif a.kind == "select_slot":
        d = db.execute(select(m.Draft).where(m.Draft.workspace_id == ws.id, m.Draft.id == p["draft_id"])).scalar_one()
        if d.status != "draft":
            raise ValueError(f"the draft is {d.status}; its window can no longer be changed")
        a.undo = {"draft_id": d.id, "slot_key": d.slot_key}
        _set_slot(db, d, p["slot_key"])
    elif a.kind == "add_slot":
        n = db.execute(select(m.Slot).where(m.Slot.workspace_id == ws.id)).scalars().all()
        key = f"W-U{len(n) + 1}"
        ref = next((s for s in n if s.equipment_key == p["machine"]), None)
        row = {"key": key, "equipment_key": p["machine"], "start": p["start"], "end": p["end"], "qualification": ref.qualification if ref else "",
               "part_sku": ref.part_sku if ref else "", "deadline": ref.deadline.isoformat() if ref and ref.deadline else None}
        b = ingest.ingest_rows(db, ws.id, user_id, "slots", [row], source="manual-edit", filename=f"slot_{key}.json")
        a.undo = {"revert_batch": b.id}
        a.payload = {**p, "key": key}
    a.status, a.applied_by = "applied", user_id


def _set_slot(db: Session, d: m.Draft, key: str | None) -> None:
    rep = analysis.plan_report(db, analysis.resolve_scope(db, d.workspace_id, d.equipment_key, d.shift_key))
    slot = next((s for s in rep["slots"] if s["key"] == key), None)
    body = dict(d.body)
    body["window"] = None if slot is None else {k: slot[k] for k in ("key", "start", "end", "label", "technician", "technician_name", "lost_units", "lost_minutes")}
    d.slot_key, d.body, d.updated_at = key, body, m.now()


def undo(db: Session, ws: m.Workspace, a: m.PendingAction) -> None:
    if a.status != "applied" or not a.undo:
        raise ValueError("nothing to undo")
    if "revert_batch" in a.undo:
        b = db.execute(select(m.ImportBatch).where(m.ImportBatch.workspace_id == ws.id, m.ImportBatch.id == a.undo["revert_batch"])).scalar_one()
        ingest.revert(db, b)
    else:
        d = db.execute(select(m.Draft).where(m.Draft.workspace_id == ws.id, m.Draft.id == a.undo["draft_id"])).scalar_one()
        if d.status != "draft":
            raise ValueError(f"the draft is {d.status}; undo is no longer possible")
        _set_slot(db, d, a.undo["slot_key"])
    a.status = "undone"


def recheck(db: Session, ws: m.Workspace) -> dict:
    """Run on every mode switch: pending proposals whose inputs changed become stale; drafts are re-derived."""
    cur = _scope_hash(db, ws.id)
    stale = 0
    for a in db.execute(select(m.PendingAction).where(m.PendingAction.workspace_id == ws.id, m.PendingAction.status == "proposed")).scalars():
        if a.input_hash != cur:
            a.status = "stale"
            stale += 1
    n = 0
    for d in db.execute(select(m.Draft).where(m.Draft.workspace_id == ws.id, m.Draft.status.in_(("draft", "submitted", "approved")))).scalars():
        drafts.refresh(db, d)
        n += 1
    return {"pending_marked_stale": stale, "drafts_rechecked": n}


def serialise(a: m.PendingAction) -> dict:
    return {"id": a.id, "kind": a.kind, "origin": a.origin, "payload": a.payload, "diff": a.diff, "status": a.status,
            "created_at": a.created_at.isoformat(timespec="seconds"), "can_undo": a.status == "applied" and bool(a.undo)}
