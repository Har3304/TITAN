"""Isolated demo workspaces. Sample records only ever go into a workspace of kind 'demo'."""
from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import ingest
from . import models as m
from .actions import DEFAULT_POLICY
from .models import utcnow
from .security import issue_token
from .synth import ORDER, Scenario, generate

PERSONAS = [("planner", "Priya Nair (planner)"), ("operator", "Omar Haddad (qualified operator)"), ("presenter", "Guest (presenter view)"),
            ("admin", "Workspace admin")]


def wipe(db: Session, ws_id: str) -> None:
    for model in m.WORKSPACE_TABLES:
        db.execute(delete(model).where(model.workspace_id == ws_id))  # type: ignore[attr-defined]
    db.flush()


def seed(db: Session, ws: m.Workspace, user_id: str, scenario: Scenario) -> dict:
    if ws.kind != "demo":
        raise PermissionError("sample records are only ever written to a demo workspace")
    data = generate(scenario)
    stats = {}
    for name in ORDER:
        if not data[name]:
            continue
        b = ingest.ingest_rows(db, ws.id, user_id, name, data[name], source="synthetic", filename=f"synthetic_{name}.json")
        stats[name] = b.stats
    ws.demo_script = scenario.model_dump(mode="json")
    return stats


def start(db: Session, scenario: Scenario | None = None) -> tuple[str, m.Workspace, m.User]:
    tag = secrets.token_hex(6)
    ws = m.Workspace(id=m.uid(), name="Synthetic workspace", kind="demo", mode="offline", policy={**DEFAULT_POLICY, "allow_model_data": True})
    db.add(ws)
    db.flush()
    users = {}
    for role, name in PERSONAS:
        u = m.User(id=m.uid(), email=f"{role}-{tag}@demo.titan.invalid", display_name=name, is_demo=True)
        db.add(u)
        db.flush()
        db.add(m.Membership(user_id=u.id, workspace_id=ws.id, role=role))
        users[role] = u
    db.flush()
    seed(db, ws, users["planner"].id, scenario or Scenario())
    return issue_token(db, users["planner"].id), ws, users["planner"]


def persona_token(db: Session, ws: m.Workspace, role: str) -> tuple[str, m.User]:
    if ws.kind != "demo":
        raise PermissionError("personas exist only in demo workspaces")
    row = db.execute(select(m.User).join(m.Membership, m.Membership.user_id == m.User.id).where(
        m.Membership.workspace_id == ws.id, m.Membership.role == role, m.User.is_demo.is_(True))).scalars().first()
    if row is None:
        raise LookupError("no such persona")
    return issue_token(db, row.id), row


def purge_old(db: Session, hours: int = 24) -> int:
    cutoff = utcnow() - timedelta(hours=hours)
    n = 0
    for ws in list(db.execute(select(m.Workspace).where(m.Workspace.kind == "demo", m.Workspace.created_at < cutoff)).scalars()):
        wipe(db, ws.id)
        ids = list(db.execute(select(m.Membership.user_id).where(m.Membership.workspace_id == ws.id)).scalars())
        db.execute(delete(m.Membership).where(m.Membership.workspace_id == ws.id))
        db.execute(delete(m.AuthSession).where(m.AuthSession.user_id.in_(ids)))
        db.execute(delete(m.Pref).where(m.Pref.user_id.in_(ids)))
        db.execute(delete(m.User).where(m.User.id.in_(ids), m.User.is_demo.is_(True)))
        db.delete(ws)
        n += 1
    return n
