"""Relational model, schema version 1.

Conventions
- Every business row carries ``workspace_id`` (tenant key) and, where it came from an import,
  ``batch_id`` (provenance, makes reprocessing reversible).
- Timestamps are plant-local, timezone-naive. Durations are minutes. Sensor values are stored in the
  sensor's canonical unit; the unit and value as received are kept beside it.
- Originals (``ImportBatch.original``, ``RawRow.raw``) are never modified by transformations.
- ``Fact.kind`` is the typed boundary: observed | calculated | suggested | decision.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

SCHEMA_VERSION = 1


def uid() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    """Naive UTC, for audit columns (plant-local times are stored separately and are also naive)."""
    return datetime.now(UTC).replace(tzinfo=None)


def now() -> datetime:
    """Microsecond resolution on purpose: 'latest run' and 'latest draft' are ordered by these columns,
    and two records created within the same second must not tie. Rounded to seconds only for display."""
    return utcnow()


def _pk() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=uid)


def _ws() -> Mapped[str]:
    return mapped_column(String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)


def _batch() -> Mapped[str | None]:
    return mapped_column(String(32), ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=True, index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _pk()
    email: Mapped[str] = mapped_column(String(200), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(300), default="")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = _pk()
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="fresh")  # fresh | demo
    mode: Mapped[str] = mapped_column(String(10), default="offline")  # offline | assisted | bounded
    policy: Mapped[dict] = mapped_column(JSON, default=dict)
    theme_default: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    demo_script: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # scenario INPUTS only
    data_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(12))  # admin | planner | operator | viewer | presenter


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    dataset: Mapped[str] = mapped_column(String(30))
    filename: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64))
    original: Mapped[bytes] = mapped_column(LargeBinary)  # stored separately from every transformation
    source: Mapped[str] = mapped_column(String(30), default="upload")  # upload | synthetic | manual-edit
    status: Mapped[str] = mapped_column(String(12), default="previewed")  # previewed | committed | reverted
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RawRow(Base):
    __tablename__ = "raw_rows"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str] = mapped_column(String(32), ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict] = mapped_column(JSON)  # as received
    corrected: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # human correction, original kept
    corrected_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(12))  # accepted | rejected | duplicate
    reason: Mapped[str] = mapped_column(String(300), default="")


class Equipment(Base):
    __tablename__ = "equipment"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))  # plant | line | machine
    parent_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    ideal_cycle_min: Mapped[float | None] = mapped_column(Float, nullable=True)  # minutes per unit
    valid_from: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Sensor(Base):
    __tablename__ = "sensors"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    equipment_key: Mapped[str] = mapped_column(String(60))
    quantity: Mapped[str] = mapped_column(String(30))  # vibration_velocity | temperature | ...
    unit: Mapped[str] = mapped_column(String(12))  # canonical unit
    sample_interval_s: Mapped[int] = mapped_column(Integer, default=60)
    fixed_limit: Mapped[float | None] = mapped_column(Float, nullable=True)  # comparison threshold, canonical unit


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (UniqueConstraint("workspace_id", "sensor_key", "ts"), Index("ix_reading_lookup", "workspace_id", "sensor_key", "ts"))
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    raw_row_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sensor_key: Mapped[str] = mapped_column(String(60))
    ts: Mapped[datetime] = mapped_column(DateTime)
    value: Mapped[float] = mapped_column(Float)  # canonical unit
    value_in: Mapped[float] = mapped_column(Float)  # as received
    unit_in: Mapped[str] = mapped_column(String(12))


class Shift(Base):
    __tablename__ = "shifts"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    line_key: Mapped[str] = mapped_column(String(60))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    planned_break_min: Mapped[float] = mapped_column(Float, default=0)


class MachineState(Base):
    __tablename__ = "machine_states"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    equipment_key: Mapped[str] = mapped_column(String(60), index=True)
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    state: Mapped[str] = mapped_column(String(12))  # running | stopped
    reason: Mapped[str] = mapped_column(String(120), default="")


class QualityCount(Base):
    __tablename__ = "quality_counts"
    __table_args__ = (UniqueConstraint("workspace_id", "equipment_key", "shift_key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    equipment_key: Mapped[str] = mapped_column(String(60))
    shift_key: Mapped[str] = mapped_column(String(60))
    total: Mapped[int] = mapped_column(Integer)
    good: Mapped[int] = mapped_column(Integer)
    independent: Mapped[bool] = mapped_column(Boolean, default=False)  # counted by a source independent of the machine PLC


class WorkOrder(Base):
    __tablename__ = "work_orders"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    equipment_key: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    technician_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    summary: Mapped[str] = mapped_column(String(300), default="")


class Part(Base):
    """Versioned: the current record for a SKU is the newest row. Reverting a batch restores the previous."""

    __tablename__ = "parts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    sku: Mapped[str] = mapped_column(String(60), index=True)
    name: Mapped[str] = mapped_column(String(120))
    equipment_key: Mapped[str] = mapped_column(String(60))
    qty_required: Mapped[int] = mapped_column(Integer, default=1)
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    eta: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    supplier: Mapped[str] = mapped_column(String(120), default="")
    unit_cost: Mapped[float | None] = mapped_column(Float, nullable=True)


class Technician(Base):
    __tablename__ = "technician_windows"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(120))
    qualification: Mapped[str] = mapped_column(String(60))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)


class Commitment(Base):
    __tablename__ = "commitments"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    equipment_key: Mapped[str] = mapped_column(String(60))
    units_due: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime] = mapped_column(DateTime)
    customer: Mapped[str] = mapped_column(String(120), default="")


class Slot(Base):
    __tablename__ = "slots"
    __table_args__ = (UniqueConstraint("workspace_id", "key"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    batch_id: Mapped[str | None] = _batch()
    key: Mapped[str] = mapped_column(String(60))
    equipment_key: Mapped[str] = mapped_column(String(60))
    start: Mapped[datetime] = mapped_column(DateTime)
    end: Mapped[datetime] = mapped_column(DateTime)
    qualification: Mapped[str] = mapped_column(String(60), default="")
    part_sku: Mapped[str] = mapped_column(String(60), default="")
    deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Run(Base):
    __tablename__ = "runs"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    created_by: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(12), default="pipeline")  # pipeline | ask
    mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued|running|paused|completed|failed|cancelled
    step_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    input_hash: Mapped[str] = mapped_column(String(64), default="")
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    replay_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RunStep(Base):
    __tablename__ = "run_steps"
    __table_args__ = (UniqueConstraint("run_id", "name"),)
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(30))
    seq: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))  # completed | failed
    output: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    duration_ms: Mapped[float] = mapped_column(Float, default=0)


class RunEvent(Base):
    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = _ws()
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Trace(Base):
    __tablename__ = "traces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = _ws()
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(30))
    label: Mapped[str] = mapped_column(String(24))  # deterministic | fixed-workflow | model | replay | verifier
    decision: Mapped[str] = mapped_column(String(400))
    tool: Mapped[str] = mapped_column(String(40), default="")
    params: Mapped[dict] = mapped_column(JSON, default=dict)  # sanitised
    result: Mapped[dict] = mapped_column(JSON, default=dict)  # summary only
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    duration_ms: Mapped[float] = mapped_column(Float, default=0)
    cost: Mapped[dict] = mapped_column(JSON, default=dict)


class Fact(Base):
    __tablename__ = "facts"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # observed | calculated | suggested | decision
    type: Mapped[str] = mapped_column(String(40))
    subject: Mapped[str] = mapped_column(String(120))
    value: Mapped[dict] = mapped_column(JSON)
    unit: Mapped[str] = mapped_column(String(20), default="")
    source: Mapped[dict] = mapped_column(JSON, default=dict)  # function, version, inputs, batches
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Draft(Base):
    __tablename__ = "drafts"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    run_id: Mapped[str] = mapped_column(String(32), index=True)
    created_by: Mapped[str] = mapped_column(String(32))
    equipment_key: Mapped[str] = mapped_column(String(60))
    shift_key: Mapped[str] = mapped_column(String(60))
    slot_key: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft|submitted|approved|rejected|stale
    body: Mapped[dict] = mapped_column(JSON, default=dict)
    notes: Mapped[str] = mapped_column(Text, default="")
    input_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    draft_id: Mapped[str] = mapped_column(String(32), ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    reviewer_id: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(10))  # approved | rejected
    input_hash: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    invalid_reason: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class PendingAction(Base):
    __tablename__ = "pending_actions"
    id: Mapped[str] = _pk()
    workspace_id: Mapped[str] = _ws()
    created_by: Mapped[str] = mapped_column(String(32))
    origin: Mapped[str] = mapped_column(String(24))  # ask | automation
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    diff: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed|applied|rejected|stale|undone
    input_hash: Mapped[str] = mapped_column(String(64))
    undo: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    applied_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Pref(Base):
    __tablename__ = "prefs"
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    theme: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workspace_id: Mapped[str] = _ws()
    user_id: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime, default=now)


class Idempotency(Base):
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    endpoint: Mapped[str] = mapped_column(String(60))
    response: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


WORKSPACE_TABLES = [
    Audit, PendingAction, Approval, Draft, Fact, Trace, RunEvent, RunStep, Run, Slot, Commitment, Technician, Part,
    WorkOrder, QualityCount, MachineState, Shift, Reading, Sensor, Equipment, RawRow, ImportBatch,
]
