"""HTTP API. Every workspace route resolves the caller's membership first (see security.workspace_ctx)
and every query is filtered by workspace id, so guessing an id of another tenant returns 404."""
from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import __version__, actions, analysis, demo, drafts, exports, ingest, runs, synth
from . import models as m
from .agents import ask as ask_mod
from .agents import providers
from .agents.tools import ROLES, TOOLS
from .config import get_settings
from .db import get_db, new_session
from .security import ROLES as USER_ROLES
from .security import Ctx, Principal, current_user, hash_password, issue_token, verify_password, workspace_ctx
from .themes import Theme

router = APIRouter(prefix="/api")
W = "/workspaces/{ws_id}"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _one(c: Ctx, model, id_: str):
    obj = c.db.execute(select(model).where(model.workspace_id == c.ws.id, model.id == id_)).scalar_one_or_none()
    if obj is None:
        raise HTTPException(404, "Not found")
    return obj


def _scope(c: Ctx, machine: str | None, shift: str | None) -> analysis.Scope:
    try:
        return analysis.resolve_scope(c.db, c.ws.id, machine, shift)
    except analysis.Missing as exc:
        raise HTTPException(409, str(exc)) from None


def _ws_json(ws: m.Workspace, role: str) -> dict:
    return {"id": ws.id, "name": ws.name, "kind": ws.kind, "mode": ws.mode, "policy": ws.policy or {}, "data_version": ws.data_version,
            "role": role, "theme_default": ws.theme_default, "demo_script": ws.demo_script if ws.kind == "demo" else None}


# ---- meta, auth, demo -------------------------------------------------------------------------------
@router.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@router.get("/meta")
def meta():
    return {
        "version": __version__, "schema_version": m.SCHEMA_VERSION, "provider": providers.status(),
        "modes": {"offline": "Rules and algorithms only. No external requests.",
                  "assisted": "A model may choose which evidence to request. Changes are proposed with a preview.",
                  "bounded": "Allowlisted, reversible internal steps are applied automatically under workspace policy."},
        "roles": [{"name": r.name, "purpose": r.purpose, "tools": sorted(r.tools), "max_calls": r.max_calls, "stop": r.stop} for r in ROLES.values()],
        "tools": [{"name": t.name, "description": t.description, "produces": t.kind} for t in TOOLS.values()],
        "datasets": [{"name": s.name, "description": s.description, "columns": s.columns.split(",")} for s in ingest.SPECS.values()],
        "import_order": synth.ORDER, "limits": {"max_upload_bytes": get_settings().max_upload_bytes, "max_rows": get_settings().max_rows},
        "boundary": drafts.BOUNDARY,
    }


class Register(Strict):
    email: str = Field(pattern=r"^[^@\s]{1,80}@[^@\s]{1,100}\.[^@\s]{2,20}$")
    password: str = Field(min_length=10, max_length=200)
    display_name: str = Field(min_length=1, max_length=80)
    workspace_name: str = Field("My plant", min_length=1, max_length=80)


class Login(Strict):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


@router.post("/auth/register")
def register(body: Register, db: Session = Depends(get_db)):
    if db.execute(select(m.User).where(m.User.email == body.email.lower())).first():
        raise HTTPException(409, "That email is already registered")
    u = m.User(id=m.uid(), email=body.email.lower(), display_name=body.display_name.strip(), password_hash=hash_password(body.password))
    ws = m.Workspace(id=m.uid(), name=body.workspace_name.strip(), kind="fresh", policy=dict(actions.DEFAULT_POLICY))
    db.add_all([u, ws])
    db.flush()
    db.add(m.Membership(user_id=u.id, workspace_id=ws.id, role="admin"))
    token = issue_token(db, u.id)
    db.commit()
    return {"token": token, "workspace_id": ws.id}


@router.post("/auth/login")
def login(body: Login, db: Session = Depends(get_db)):
    u = db.execute(select(m.User).where(m.User.email == body.email.lower())).scalar_one_or_none()
    if u is None or u.is_demo or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Email or password is not correct")
    token = issue_token(db, u.id)
    db.commit()
    return {"token": token}


@router.post("/auth/logout")
def logout(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(m.AuthSession, p.token_hash)
    if s:
        db.delete(s)
        db.commit()
    return {"ok": True}


@router.get("/me")
def me(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(m.Workspace, m.Membership.role).join(m.Membership, m.Membership.workspace_id == m.Workspace.id)
                      .where(m.Membership.user_id == p.user.id).order_by(m.Workspace.created_at)).all()
    pref = db.get(m.Pref, p.user.id)
    return {"user": {"id": p.user.id, "email": p.user.email, "display_name": p.user.display_name, "is_demo": p.user.is_demo},
            "workspaces": [_ws_json(ws, role) for ws, role in rows], "theme": pref.theme if pref else None}


@router.post("/demo/start")
def demo_start(db: Session = Depends(get_db)):
    token, ws, user = demo.start(db)
    db.commit()
    return {"token": token, "workspace_id": ws.id, "persona": "planner"}


class Persona(Strict):
    role: Literal["planner", "operator", "presenter", "admin"]


@router.post(W + "/demo/persona")
def demo_persona(body: Persona, c: Ctx = Depends(workspace_ctx)):
    if c.ws.kind != "demo" or not c.user.is_demo:
        raise HTTPException(403, "Personas exist only in the demo workspace")
    token, user = demo.persona_token(c.db, c.ws, body.role)
    c.db.commit()
    return {"token": token, "display_name": user.display_name, "role": body.role}


class Reset(Strict):
    scenario: synth.Scenario | None = None


@router.post(W + "/demo/reset")
def demo_reset(body: Reset, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    if c.ws.kind != "demo":
        raise HTTPException(403, "Only a demo workspace can be reset to sample data")
    try:
        data_version = c.ws.data_version
        demo.wipe(c.db, c.ws.id)
        stats = demo.seed(c.db, c.ws, c.user.id, body.scenario or synth.Scenario())
        c.ws.mode = "offline"
        c.ws.data_version = data_version + 1
    except (ValueError, ingest.ImportError_) as exc:
        c.db.rollback()
        raise HTTPException(422, str(exc)) from None
    c.audit("demo.reset", custom=body.scenario is not None)
    c.db.commit()
    return {"ok": True, "stats": stats}


@router.get("/synthetic/{dataset}.csv")
def synthetic_csv(dataset: str, seed: int = 7, p: Principal = Depends(current_user)):
    if dataset not in synth.ORDER:
        raise HTTPException(404, "Not found")
    data = synth.generate(synth.Scenario(seed=max(0, min(seed, 2**31 - 1))))
    return PlainTextResponse(synth.to_csv(data[dataset]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="synthetic_{dataset}.csv"'})


# ---- workspaces ---------------------------------------------------------------------------------------
class NewWorkspace(Strict):
    name: str = Field(min_length=1, max_length=80)


@router.post("/workspaces")
def create_workspace(body: NewWorkspace, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    if p.user.is_demo:
        raise HTTPException(403, "Create an account to open your own workspace")
    ws = m.Workspace(id=m.uid(), name=body.name.strip(), kind="fresh", policy=dict(actions.DEFAULT_POLICY))
    db.add(ws)
    db.flush()
    db.add(m.Membership(user_id=p.user.id, workspace_id=ws.id, role="admin"))
    db.commit()
    return _ws_json(ws, "admin")


class WsPatch(Strict):
    name: str | None = Field(None, min_length=1, max_length=80)
    mode: Literal["offline", "assisted", "bounded"] | None = None
    policy: dict | None = None
    theme_default: Theme | None = None


@router.patch(W)
def patch_workspace(body: WsPatch, c: Ctx = Depends(workspace_ctx)):
    out: dict = {}
    if body.mode is not None and body.mode != c.ws.mode:
        c.need("edit")
        c.audit("workspace.mode", before=c.ws.mode, after=body.mode)
        c.ws.mode = body.mode
        out["recheck"] = actions.recheck(c.db, c.ws)  # validated work is kept, pending actions are re-validated
    if body.name is not None or body.policy is not None or body.theme_default is not None:
        c.need("admin")
        if body.name is not None:
            c.ws.name = body.name.strip()
        if body.policy is not None:
            auto = [k for k in body.policy.get("auto_apply", []) if k in actions.AUTO_ELIGIBLE]
            c.ws.policy = {"auto_apply": auto, "allow_model_data": bool(body.policy.get("allow_model_data", False))}
            c.audit("workspace.policy", policy=c.ws.policy)
        if body.theme_default is not None:
            c.ws.theme_default = body.theme_default.model_dump()
    c.db.commit()
    return {**_ws_json(c.ws, c.role), **out, "provider": providers.status()}


@router.get(W + "/members")
def members(c: Ctx = Depends(workspace_ctx)):
    c.need("admin")
    rows = c.db.execute(select(m.User, m.Membership.role).join(m.Membership, m.Membership.user_id == m.User.id)
                        .where(m.Membership.workspace_id == c.ws.id)).all()
    return [{"id": u.id, "email": u.email, "display_name": u.display_name, "role": r} for u, r in rows]


class Member(Strict):
    email: str = Field(max_length=200)
    role: Literal["admin", "planner", "operator", "viewer", "presenter"]


@router.post(W + "/members")
def add_member(body: Member, c: Ctx = Depends(workspace_ctx)):
    c.need("admin")
    assert body.role in USER_ROLES
    u = c.db.execute(select(m.User).where(m.User.email == body.email.lower(), m.User.is_demo.is_(False))).scalar_one_or_none()
    if u is None or c.ws.kind == "demo":
        raise HTTPException(404, "No account with that email. Ask them to register first.")
    mem = c.db.get(m.Membership, (u.id, c.ws.id))
    if mem:
        mem.role = body.role
    else:
        c.db.add(m.Membership(user_id=u.id, workspace_id=c.ws.id, role=body.role))
    c.audit("member.set", email=u.email, role=body.role)
    c.db.commit()
    return {"ok": True}


# ---- overview and planning ----------------------------------------------------------------------------
@router.get(W + "/overview")
def overview(machine: str | None = None, shift: str | None = None, series: bool = True, c: Ctx = Depends(workspace_ctx)):
    base = {"workspace": _ws_json(c.ws, c.role), "redacted": c.redact, "provider": providers.status()}
    try:
        sc = analysis.resolve_scope(c.db, c.ws.id, machine, shift)
    except analysis.Missing as exc:
        return {**base, "empty": True, "reason": str(exc), "imports": ingest.batch_counts(c.db, c.ws.id)}
    machines = list(c.db.execute(select(m.Equipment).where(m.Equipment.workspace_id == c.ws.id, m.Equipment.kind == "machine")
                                 .order_by(m.Equipment.position, m.Equipment.key)).scalars())
    line = []
    for mc in machines:
        rep = analysis.oee_report(c.db, analysis.Scope(c.ws.id, mc, sc.shift))
        line.append({"key": mc.key, "name": mc.name, "position": mc.position, "selected": mc.key == sc.machine.key,
                     "oee_status": rep["result"]["status"], "oee_pct": (rep["result"].get("oee") or {}).get("pct") if rep["result"].get("oee") else None,
                     "losses_min": rep["result"].get("losses_min")})
    try:
        plan = analysis.plan_report(c.db, sc, redact=c.redact)
        ihash = analysis.input_hash(c.db, sc)
    except analysis.Missing as exc:
        plan, ihash = {"slots": [], "recommended": None, "part": None, "blocked": str(exc), "technicians": [], "commitments": [], "stops": []}, None
    last_run = c.db.execute(select(m.Run).where(m.Run.workspace_id == c.ws.id, m.Run.kind == "pipeline").order_by(m.Run.created_at.desc(), m.Run.id)).scalars().first()
    draft = c.db.execute(select(m.Draft).where(m.Draft.workspace_id == c.ws.id, m.Draft.equipment_key == sc.machine.key, m.Draft.shift_key == sc.shift.key)
                         .order_by(m.Draft.created_at.desc(), m.Draft.updated_at.desc())).scalars().first()
    dflags = drafts.refresh(c.db, draft) if draft else None
    c.db.commit()
    shifts = list(c.db.execute(select(m.Shift.key).where(m.Shift.workspace_id == c.ws.id).order_by(m.Shift.start.desc())).scalars())
    return {
        **base, "empty": False, "machine": {"key": sc.machine.key, "name": sc.machine.name, "ideal_cycle_min": sc.machine.ideal_cycle_min},
        "shift": {"key": sc.shift.key, "start": sc.shift.start.isoformat(), "end": sc.shift.end.isoformat()}, "shifts": shifts, "line": line,
        "kpi": analysis.oee_report(c.db, sc), "telemetry": analysis.telemetry_report(c.db, sc, include_series=series), "plan": plan,
        "input_hash": ihash[:12] if ihash else None,
        "run": None if last_run is None else {"id": last_run.id, "status": last_run.status, "current": last_run.input_hash == ihash,
                                              "created_at": last_run.created_at.isoformat(timespec="seconds")},
        "draft": None if draft is None or dflags is None else {"id": draft.id, "status": draft.status, "slot_key": draft.slot_key, "outdated": dflags["outdated"]},
    }


class WindowBody(Strict):
    machine: str | None = Field(None, max_length=60)
    shift: str | None = Field(None, max_length=60)
    start: datetime
    end: datetime


@router.post(W + "/plan/evaluate")
def plan_evaluate(body: WindowBody, c: Ctx = Depends(workspace_ctx)):
    """Checks a proposed window (used while dragging). Read-only: nothing is saved."""
    try:
        return analysis.evaluate_window(c.db, _scope(c, body.machine, body.shift), body.start.replace(tzinfo=None), body.end.replace(tzinfo=None))
    except analysis.Missing as exc:
        raise HTTPException(409, str(exc)) from None


# ---- imports -----------------------------------------------------------------------------------------
class ImportBody(Strict):
    dataset: str = Field(max_length=30)
    filename: str = Field("upload.csv", max_length=200)
    content: str


def _batch_json(b: m.ImportBatch) -> dict:
    return {"id": b.id, "dataset": b.dataset, "filename": b.filename, "sha256": b.sha256, "source": b.source, "status": b.status, "stats": b.stats,
            "created_at": b.created_at.isoformat(timespec="seconds"), "bytes": len(b.original)}


@router.post(W + "/imports/preview")
def import_preview(body: ImportBody, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    try:
        b = ingest.preview(c.db, c.ws.id, c.user.id, body.dataset, body.filename, body.content.encode("utf-8"))
    except ingest.ImportError_ as exc:
        raise HTTPException(422, str(exc)) from None
    c.audit("import.preview", batch=b.id, dataset=b.dataset, stats=b.stats)
    c.db.commit()
    return _batch_json(b)


@router.get(W + "/imports")
def import_list(c: Ctx = Depends(workspace_ctx)):
    rows = c.db.execute(select(m.ImportBatch).where(m.ImportBatch.workspace_id == c.ws.id).order_by(m.ImportBatch.created_at.desc(), m.ImportBatch.id)).scalars()
    return [_batch_json(b) for b in rows]


@router.get(W + "/imports/{batch_id}")
def import_get(batch_id: str, status: str | None = None, limit: int = 200, c: Ctx = Depends(workspace_ctx)):
    b = _one(c, m.ImportBatch, batch_id)
    q = select(m.RawRow).where(m.RawRow.batch_id == b.id)
    if status in ("accepted", "rejected", "duplicate"):
        q = q.where(m.RawRow.status == status)
    rows = c.db.execute(q.order_by((m.RawRow.status == "accepted"), m.RawRow.line_no).limit(max(1, min(limit, 1000)))).scalars()
    return {**_batch_json(b), "rows": [{"id": r.id, "line": r.line_no, "raw": r.raw, "corrected": r.corrected, "status": r.status, "reason": r.reason}
                                       for r in rows]}


@router.get(W + "/imports/{batch_id}/original")
def import_original(batch_id: str, c: Ctx = Depends(workspace_ctx)):
    c.need("export_full")
    b = _one(c, m.ImportBatch, batch_id)
    return Response(b.original, media_type="application/octet-stream", headers={"Content-Disposition": f'attachment; filename="{b.filename}"'})


class Correction(Strict):
    values: dict[str, str | int | float | bool | None]


@router.patch(W + "/imports/{batch_id}/rows/{row_id}")
def import_correct(batch_id: str, row_id: str, body: Correction, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    b = _one(c, m.ImportBatch, batch_id)
    if b.status == "committed":
        raise HTTPException(409, "Revert the batch before correcting rows")
    r = c.db.execute(select(m.RawRow).where(m.RawRow.batch_id == b.id, m.RawRow.id == row_id)).scalar_one_or_none()
    if r is None:
        raise HTTPException(404, "Not found")
    if len(body.values) > 30:
        raise HTTPException(422, "Too many fields")
    r.corrected = {**r.raw, **{str(k)[:60].lower(): v for k, v in body.values.items()}}
    r.corrected_by = c.user.id
    c.db.flush()
    ingest.validate_batch(c.db, b)
    c.audit("import.correct", batch=b.id, line=r.line_no)
    c.db.commit()
    return {"id": r.id, "line": r.line_no, "status": r.status, "reason": r.reason, "stats": b.stats}


@router.post(W + "/imports/{batch_id}/{op}")
def import_op(batch_id: str, op: Literal["commit", "revert", "reprocess"], c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    b = _one(c, m.ImportBatch, batch_id)
    if op == "commit":
        if b.status == "reverted":
            b.status = "previewed"
        ingest.commit(c.db, b)
    elif op == "revert":
        ingest.revert(c.db, b)
    else:
        ingest.reprocess(c.db, b)
    c.audit(f"import.{op}", batch=b.id, dataset=b.dataset, stats=b.stats)
    c.db.commit()
    return _batch_json(b)


# ---- runs ----------------------------------------------------------------------------------------------
class RunBody(Strict):
    machine: str | None = Field(None, max_length=60)
    shift: str | None = Field(None, max_length=60)
    step_mode: bool = False


def _run_json(c: Ctx, r: m.Run, detail: bool = False) -> dict:
    out = {"id": r.id, "kind": r.kind, "status": r.status, "mode": r.mode, "step_mode": r.step_mode, "params": r.params, "error": r.error or None,
           "created_at": r.created_at.isoformat(timespec="seconds"), "updated_at": r.updated_at.isoformat(timespec="seconds"), "input_hash": r.input_hash[:12], "replay_of": r.replay_of,
           "result": r.result}
    if detail:
        steps = c.db.execute(select(m.RunStep).where(m.RunStep.run_id == r.id).order_by(m.RunStep.seq)).scalars()
        out["steps"] = [{"name": s.name, "seq": s.seq, "status": s.status, "output": s.output, "ms": s.duration_ms} for s in steps]
        out["step_order"] = runs.STEPS
    return drafts.redact_value(out) if c.redact else out


@router.post(W + "/runs")
def run_create(body: RunBody, c: Ctx = Depends(workspace_ctx), idempotency_key: str | None = Header(default=None)):
    c.need("edit")
    key = (idempotency_key or "")[:100]
    if key:
        prev = c.db.get(m.Idempotency, (key, c.ws.id, c.user.id))
        if prev:
            return {**prev.response, "idempotent_replay": True}
    run = runs.create_run(c.db, c.ws, c.user.id, body.machine, body.shift, body.step_mode)
    resp = {"id": run.id, "status": run.status}
    if key:
        c.db.add(m.Idempotency(key=key, workspace_id=c.ws.id, user_id=c.user.id, endpoint="runs.create", response=resp))
    c.audit("run.create", run=run.id)
    c.db.commit()
    runs.launch(run.id)
    return resp


@router.get(W + "/runs")
def run_list(c: Ctx = Depends(workspace_ctx)):
    rows = c.db.execute(select(m.Run).where(m.Run.workspace_id == c.ws.id).order_by(m.Run.created_at.desc(), m.Run.id).limit(100)).scalars()
    return [_run_json(c, r) for r in rows]


@router.get(W + "/runs/{run_id}")
def run_get(run_id: str, c: Ctx = Depends(workspace_ctx)):
    return _run_json(c, _one(c, m.Run, run_id), detail=True)


@router.post(W + "/runs/{run_id}/{op}")
def run_op(run_id: str, op: Literal["cancel", "advance", "resume", "replay"], c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    r = _one(c, m.Run, run_id)
    if r.kind != "pipeline":
        raise HTTPException(409, "Only pipeline runs support this")
    if op == "cancel":
        if r.status in runs.TERMINAL:
            return {"id": r.id, "status": r.status}
        r.cancel_requested = True
        if r.status in ("paused", "interrupted", "queued"):
            r.status = "cancelled"
            runs.emit(c.db, r, "run.cancelled", {"by": "user"})
        c.db.commit()
        return {"id": r.id, "status": r.status, "cancel_requested": True}
    if op == "replay":
        new = runs.create_run(c.db, c.ws, c.user.id, r.params.get("machine"), r.params.get("shift"), False, replay_of=r.id)
        c.db.commit()
        runs.launch(new.id)
        return {"id": new.id, "status": new.status, "replay_of": r.id, "inputs_unchanged": new.input_hash == r.input_hash}
    if r.status not in ("paused", "interrupted"):
        raise HTTPException(409, f"Run is {r.status}")
    c.db.commit()
    runs.launch(r.id)
    return {"id": r.id, "status": "running"}


def _events(db: Session, ws_id: str, run_id: str, after: int) -> list[m.RunEvent]:
    return list(db.execute(select(m.RunEvent).where(m.RunEvent.workspace_id == ws_id, m.RunEvent.run_id == run_id, m.RunEvent.seq > after)
                           .order_by(m.RunEvent.seq).limit(500)).scalars())


@router.get(W + "/runs/{run_id}/events")
def run_events(run_id: str, after: int = 0, c: Ctx = Depends(workspace_ctx)):
    r = _one(c, m.Run, run_id)
    return {"status": r.status, "events": [{"seq": e.seq, "type": e.type, "payload": e.payload, "ts": e.ts.isoformat(timespec="seconds")} for e in _events(c.db, c.ws.id, r.id, after)]}


@router.get(W + "/runs/{run_id}/stream")
def run_stream(run_id: str, after: int = 0, c: Ctx = Depends(workspace_ctx), last_event_id: str | None = Header(default=None)):
    """Server-sent events. Reconnect with ?after=<last seq> (or Last-Event-ID): sequence numbers are
    unique per run, so a client can drop anything it has already seen."""
    r = _one(c, m.Run, run_id)
    ws_id, rid = c.ws.id, r.id
    start = max(after, int(last_event_id) if last_event_id and last_event_id.isdigit() else 0)

    def gen():
        seq = start
        deadline = time.monotonic() + 55
        while time.monotonic() < deadline:
            db = new_session()
            try:
                evs = _events(db, ws_id, rid, seq)
                status = db.execute(select(m.Run.status).where(m.Run.id == rid)).scalar_one()
            finally:
                db.close()
            for e in evs:
                seq = e.seq
                data = json.dumps({"seq": e.seq, "type": e.type, "payload": e.payload, "ts": e.ts.isoformat(timespec="seconds")})
                yield f"id: {e.seq}\nevent: {e.type}\ndata: {data}\n\n"
            if not evs and status in (*runs.TERMINAL, "paused", "interrupted"):
                yield f"event: end\ndata: {json.dumps({'status': status, 'seq': seq})}\n\n"
                return
            if not evs:
                time.sleep(0.15)
        yield f"event: end\ndata: {json.dumps({'status': 'reconnect', 'seq': seq})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.get(W + "/runs/{run_id}/trace")
def run_trace(run_id: str, c: Ctx = Depends(workspace_ctx)):
    r = _one(c, m.Run, run_id)
    rows = c.db.execute(select(m.Trace).where(m.Trace.workspace_id == c.ws.id, m.Trace.run_id == r.id).order_by(m.Trace.seq)).scalars()
    out = [{"seq": t.seq, "role": t.role, "label": t.label, "decision": t.decision, "tool": t.tool, "params": t.params, "result": t.result,
            "evidence": t.evidence_refs, "ms": t.duration_ms, "cost": t.cost} for t in rows]
    return {"run_id": r.id, "trace": drafts.redact_value(out) if c.redact else out}


# ---- evidence --------------------------------------------------------------------------------------------
def _fact_json(c: Ctx, f: m.Fact) -> dict:
    out = {"id": f.id, "run_id": f.run_id, "kind": f.kind, "type": f.type, "subject": f.subject, "value": f.value, "source": f.source,
           "created_at": f.created_at.isoformat(timespec="seconds")}
    return drafts.redact_value(out) if c.redact else out


@router.get(W + "/evidence")
def evidence_list(run_id: str | None = None, kind: str | None = None, c: Ctx = Depends(workspace_ctx)):
    q = select(m.Fact).where(m.Fact.workspace_id == c.ws.id)
    if run_id:
        q = q.where(m.Fact.run_id == run_id)
    if kind in ("observed", "calculated", "suggested", "decision"):
        q = q.where(m.Fact.kind == kind)
    return [_fact_json(c, f) for f in c.db.execute(q.order_by(m.Fact.created_at.desc(), m.Fact.id).limit(300)).scalars()]


@router.get(W + "/evidence/{fact_id}")
def evidence_get(fact_id: str, c: Ctx = Depends(workspace_ctx)):
    return _fact_json(c, _one(c, m.Fact, fact_id))


# ---- ask and proposed actions -----------------------------------------------------------------------------
class AskBody(Strict):
    question: str = Field(min_length=2, max_length=500)
    machine: str | None = Field(None, max_length=60)
    shift: str | None = Field(None, max_length=60)
    record: str | None = Field(None, max_length=120)
    draft_id: str | None = Field(None, max_length=32)


@router.get(W + "/ask/suggestions")
def ask_suggestions(record: str | None = None, c: Ctx = Depends(workspace_ctx)):
    return {"record": record, "questions": ask_mod.suggestions(record)}


@router.post(W + "/ask")
def ask(body: AskBody, c: Ctx = Depends(workspace_ctx)):
    c.need("ask")
    try:
        out = ask_mod.answer(c.db, c.ws, c.user, body.question, body.model_dump(exclude={"question"}), c.redact, c.can("edit"))
    except analysis.Missing as exc:
        raise HTTPException(409, str(exc)) from None
    c.audit("ask", run=out["run_id"], investigator=out["investigator"])
    c.db.commit()
    return out


class ActionBody(Strict):
    kind: Literal["set_part_eta", "select_slot", "add_slot"]
    payload: dict


@router.post(W + "/actions")
def action_propose(body: ActionBody, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    try:
        a = actions.propose(c.db, c.ws, c.user.id, "user", body.kind, body.payload)
    except (ValueError, KeyError, analysis.Missing) as exc:
        raise HTTPException(422, str(exc)) from None
    c.db.commit()
    return actions.serialise(a)


@router.get(W + "/actions")
def action_list(c: Ctx = Depends(workspace_ctx)):
    rows = c.db.execute(select(m.PendingAction).where(m.PendingAction.workspace_id == c.ws.id).order_by(m.PendingAction.created_at.desc(), m.PendingAction.id).limit(50)).scalars()
    return [actions.serialise(a) for a in rows]


@router.post(W + "/actions/{action_id}/{op}")
def action_op(action_id: str, op: Literal["apply", "reject", "undo"], c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    a = _one(c, m.PendingAction, action_id)
    try:
        if op == "apply":
            actions.apply(c.db, c.ws, c.user.id, a)
        elif op == "undo":
            actions.undo(c.db, c.ws, a)
        elif a.status == "proposed":
            a.status = "rejected"
    except ValueError as exc:
        c.db.commit()  # keeps a 'stale' marking
        raise HTTPException(409, str(exc)) from None
    c.audit(f"action.{op}", action_id=a.id, kind=a.kind, payload=a.payload)
    c.db.commit()
    return actions.serialise(a)


# ---- drafts, review, export ---------------------------------------------------------------------------------
def _draft(c: Ctx, draft_id: str) -> tuple[m.Draft, dict]:
    d = _one(c, m.Draft, draft_id)
    return d, drafts.refresh(c.db, d)


@router.get(W + "/drafts")
def draft_list(c: Ctx = Depends(workspace_ctx)):
    out = []
    for d in c.db.execute(select(m.Draft).where(m.Draft.workspace_id == c.ws.id).order_by(m.Draft.created_at.desc(), m.Draft.updated_at.desc()).limit(50)).scalars():
        out.append(drafts.serialise(c.db, d, drafts.refresh(c.db, d), c.redact))
    c.db.commit()
    return out


@router.get(W + "/drafts/{draft_id}")
def draft_get(draft_id: str, c: Ctx = Depends(workspace_ctx)):
    d, flags = _draft(c, draft_id)
    c.db.commit()
    return drafts.serialise(c.db, d, flags, c.redact)


class DraftPatch(Strict):
    notes: str = Field(max_length=2000)


@router.patch(W + "/drafts/{draft_id}")
def draft_patch(draft_id: str, body: DraftPatch, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    d, flags = _draft(c, draft_id)
    if d.status != "draft":
        raise HTTPException(409, f"The request is {d.status}; notes can no longer be edited")
    d.notes = body.notes
    c.db.commit()
    return drafts.serialise(c.db, d, flags, c.redact)


class ReviewBody(Strict):
    decision: Literal["approved", "rejected"]
    note: str = Field("", max_length=1000)


@router.post(W + "/drafts/{draft_id}/submit")
def draft_submit(draft_id: str, c: Ctx = Depends(workspace_ctx)):
    c.need("edit")
    d, flags = _draft(c, draft_id)
    try:
        drafts.submit(c.db, d, flags)
    except ValueError as exc:
        c.db.commit()
        raise HTTPException(409, str(exc)) from None
    c.audit("draft.submit", draft=d.id, window=d.slot_key, input_hash=d.input_hash[:12])
    c.db.commit()
    return drafts.serialise(c.db, d, flags, c.redact)


@router.post(W + "/drafts/{draft_id}/review")
def draft_review(draft_id: str, body: ReviewBody, c: Ctx = Depends(workspace_ctx)):
    c.need("review")
    d, flags = _draft(c, draft_id)
    try:
        a = drafts.review(c.db, d, c.user, body.decision, body.note, flags)
    except ValueError as exc:
        c.db.commit()
        raise HTTPException(409, str(exc)) from None
    run_id = d.run_id
    c.db.add(m.Fact(id=m.uid(), workspace_id=c.ws.id, run_id=run_id, kind="decision", type="review", subject=d.equipment_key,
                    value={"draft_id": d.id, "decision": body.decision, "window": d.slot_key, "expires_at": a.expires_at.isoformat(timespec="seconds")},
                    source={"actor": "human reviewer", "role": c.role, "input_hash": d.input_hash[:12]}))
    c.audit("draft.review", draft=d.id, decision=body.decision, input_hash=d.input_hash[:12])
    c.db.commit()
    return drafts.serialise(c.db, d, flags, c.redact)


@router.get(W + "/drafts/{draft_id}/export")
def draft_export(draft_id: str, format: Literal["json", "csv", "html"] = "json", c: Ctx = Depends(workspace_ctx)):
    d, flags = _draft(c, draft_id)
    c.db.commit()
    if d.slot_key and flags["window_feasible"] is False:
        raise HTTPException(409, "The selected window is no longer feasible. Run the analysis again before exporting.")
    if d.status == "stale" or flags["outdated"]:
        raise HTTPException(409, "The data changed since this request was prepared. Run the analysis again before exporting.")
    data = drafts.serialise(c.db, d, flags, c.redact or not c.can("export_full"))
    c.audit("draft.export", draft=d.id, format=format, redacted=data["redacted"])
    c.db.commit()
    name = f"titan_work_order_{d.equipment_key}_{d.id[:8]}"
    if format == "csv":
        return Response(exports.to_csv(data), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    if format == "html":
        return Response(exports.to_html(data), media_type="text/html", headers={"Content-Disposition": f'attachment; filename="{name}.html"'})
    return Response(exports.to_json(data), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})


@router.get(W + "/reviews")
def reviews(c: Ctx = Depends(workspace_ctx)):
    apps = []
    for a in c.db.execute(select(m.Approval).where(m.Approval.workspace_id == c.ws.id).order_by(m.Approval.created_at.desc(), m.Approval.id).limit(100)).scalars():
        u = c.db.get(m.User, a.reviewer_id)
        apps.append({"id": a.id, "draft_id": a.draft_id, "action": a.action, "decision": a.decision, "reviewer_name": u.display_name if u else "?",
                     "note": a.note, "created_at": a.created_at.isoformat(timespec="seconds"), "expires_at": a.expires_at.isoformat(timespec="seconds"), "input_hash": a.input_hash[:12],
                     "valid": a.invalidated_at is None, "invalid_reason": a.invalid_reason or None})
    audit = []
    if c.can("export_full"):
        names = dict(c.db.execute(select(m.User.id, m.User.display_name).join(m.Membership, m.Membership.user_id == m.User.id)
                                  .where(m.Membership.workspace_id == c.ws.id)).all())
        for x in c.db.execute(select(m.Audit).where(m.Audit.workspace_id == c.ws.id).order_by(m.Audit.id.desc()).limit(150)).scalars():
            audit.append({"id": x.id, "action": x.action, "detail": x.detail, "ts": x.ts.isoformat(timespec="seconds"), "reviewer_name": names.get(x.user_id, "?")})
    out = {"approvals": apps, "audit": audit, "audit_visible": c.can("export_full")}
    return drafts.redact_value(out) if c.redact else out


# ---- preferences --------------------------------------------------------------------------------------------
@router.put("/prefs/theme")
def put_theme(theme: Theme, p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    pref = db.get(m.Pref, p.user.id)
    if pref:
        pref.theme, pref.updated_at = theme.model_dump(), m.now()
    else:
        db.add(m.Pref(user_id=p.user.id, theme=theme.model_dump()))
    db.commit()
    return theme


@router.delete("/prefs/theme")
def delete_theme(p: Principal = Depends(current_user), db: Session = Depends(get_db)):
    pref = db.get(m.Pref, p.user.id)
    if pref:
        db.delete(pref)
        db.commit()
    return {"ok": True}


@router.post("/themes/validate")
def validate_theme(theme: Theme):
    return theme


@router.get(W + "/stats")
def stats(c: Ctx = Depends(workspace_ctx)):
    def n(model):
        return c.db.execute(select(func.count()).select_from(model).where(model.workspace_id == c.ws.id)).scalar_one()

    return {"readings": n(m.Reading), "batches": n(m.ImportBatch), "runs": n(m.Run), "facts": n(m.Fact), "drafts": n(m.Draft), "retention":
            "Demo workspaces are deleted 24 hours after creation. Other data is kept until a workspace admin removes it."}


async def limit_body(request: Request, call_next):
    """Rejects oversized bodies before they are parsed."""
    limit = int(get_settings().max_upload_bytes * 1.5) + 4096
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > limit:
        return Response(json.dumps({"detail": "Request body too large"}), status_code=413, media_type="application/json")
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if not request.url.path.startswith(("/docs", "/redoc")):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                                           "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp
