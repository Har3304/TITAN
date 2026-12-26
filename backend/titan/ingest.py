"""Ingestion: preview -> (correct) -> commit -> revert / reprocess.

The original upload and each row as received are stored untouched. Derived rows carry ``batch_id``
so a batch can be removed again without touching anything else.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import models as m
from .config import get_settings
from .domain import telemetry


class Reject(Exception):
    pass


class ImportError_(Exception):
    """The file as a whole cannot be read (size, format, limits)."""


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,59}$")


def _raw(row: dict, name: str):
    v = row.get(name)
    if isinstance(v, str):
        v = _CTRL.sub("", v).strip()
    return None if v in ("", None) else v


def f_str(row: dict, name: str, required: bool = True, default: str = "") -> str:
    v = _raw(row, name)
    if v is None:
        if required:
            raise Reject(f"missing required field '{name}'")
        return default
    s = str(v)
    if len(s) > get_settings().max_field_chars:
        raise Reject(f"field '{name}' is too long")
    return s


def f_key(row: dict, name: str, required: bool = True) -> str:
    s = f_str(row, name, required)
    if s and not _KEY.match(s):
        raise Reject(f"field '{name}' must be a short identifier (letters, digits, _ . -)")
    return s


def f_float(row: dict, name: str, required: bool = True) -> float | None:
    v = _raw(row, name)
    if v is None:
        if required:
            raise Reject(f"missing required field '{name}'")
        return None
    if isinstance(v, bool):
        raise Reject(f"field '{name}' is not a number")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise Reject(f"field '{name}' is not a number") from None
    if not math.isfinite(x):
        raise Reject(f"field '{name}' is not a finite number")
    return x


def f_int(row: dict, name: str, required: bool = True) -> int | None:
    x = f_float(row, name, required)
    if x is None:
        return None
    if x != int(x):
        raise Reject(f"field '{name}' must be a whole number")
    return int(x)


def f_bool(row: dict, name: str, default: bool = False) -> bool:
    v = _raw(row, name)
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    s = str(v).lower()
    if s in ("1", "true", "yes", "y"):
        return True
    if s in ("0", "false", "no", "n"):
        return False
    raise Reject(f"field '{name}' must be true or false")


def f_dt(row: dict, name: str, required: bool = True) -> datetime | None:
    v = _raw(row, name)
    if v is None:
        if required:
            raise Reject(f"missing required field '{name}'")
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        raise Reject(f"field '{name}' is not an ISO date-time") from None
    if d.tzinfo is not None:
        raise Reject(f"field '{name}' carries a UTC offset; send plant-local time without an offset")
    return d.replace(microsecond=0)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


@dataclass
class VCtx:
    """Lookup sets for referential checks: database state plus rows accepted earlier in this batch."""

    equipment: dict[str, str]  # key -> kind
    sensors: dict[str, tuple[str, str]]  # key -> (quantity, canonical unit)
    shifts: set[str]


@dataclass
class Spec:
    name: str
    model: type
    key: Callable[[dict], tuple]
    clean: Callable[[dict, VCtx], dict]
    versioned: bool = False  # a changed record with the same key is a new version, not a conflict
    description: str = ""
    columns: str = ""


def _span(row: dict) -> tuple[datetime, datetime]:
    s, e = f_dt(row, "start"), f_dt(row, "end")
    assert s and e
    if e <= s:
        raise Reject("end must be after start")
    return s, e


def _equip(row: dict, v: VCtx, name: str = "equipment_key", kind: str | None = None) -> str:
    k = f_key(row, name)
    if k not in v.equipment:
        raise Reject(f"unknown equipment '{k}'")
    if kind and v.equipment[k] != kind:
        raise Reject(f"equipment '{k}' is not a {kind}")
    return k


def c_equipment(row: dict, v: VCtx) -> dict:
    kind = f_str(row, "kind").lower()
    if kind not in ("plant", "line", "machine"):
        raise Reject("kind must be plant, line or machine")
    parent = f_key(row, "parent_key", required=False) or None
    if kind != "plant" and not parent:
        raise Reject("a line or machine needs parent_key")
    cyc = f_float(row, "ideal_cycle_min", required=False)
    if cyc is not None and cyc <= 0:
        raise Reject("ideal_cycle_min must be greater than zero")
    vf, vt = f_dt(row, "valid_from", False), f_dt(row, "valid_to", False)
    if vf and vt and vt <= vf:
        raise Reject("valid_to must be after valid_from")
    return {"key": f_key(row, "key"), "name": f_str(row, "name"), "kind": kind, "parent_key": parent,
            "position": f_int(row, "position", False) or 0, "ideal_cycle_min": cyc, "valid_from": vf, "valid_to": vt}


def c_sensor(row: dict, v: VCtx) -> dict:
    q = f_str(row, "quantity").lower()
    if q not in telemetry.CANONICAL:
        raise Reject(f"unknown quantity '{q}'")
    unit = f_str(row, "unit")
    try:
        telemetry.to_canonical(q, unit, 0.0)
    except ValueError as exc:
        raise Reject(str(exc)) from None
    iv = f_int(row, "sample_interval_s", False) or 60
    if not 1 <= iv <= 3600:
        raise Reject("sample_interval_s must be between 1 and 3600")
    lim = f_float(row, "fixed_limit", False)
    return {"key": f_key(row, "key"), "equipment_key": _equip(row, v, kind="machine"), "quantity": q, "unit": telemetry.CANONICAL[q],
            "sample_interval_s": iv, "fixed_limit": None if lim is None else telemetry.to_canonical(q, unit, lim)}


def c_reading(row: dict, v: VCtx) -> dict:
    sk = f_key(row, "sensor_key")
    if sk not in v.sensors:
        raise Reject(f"unknown sensor '{sk}'")
    q, canon = v.sensors[sk]
    ts = f_dt(row, "ts")
    val = f_float(row, "value")
    unit = f_str(row, "unit", False, canon)
    try:
        value = telemetry.to_canonical(q, unit, val)  # type: ignore[arg-type]
    except ValueError as exc:
        raise Reject(str(exc)) from None
    return {"sensor_key": sk, "ts": ts, "value": value, "value_in": val, "unit_in": telemetry.normalise_unit(unit) or unit}


def c_shift(row: dict, v: VCtx) -> dict:
    s, e = _span(row)
    br = f_float(row, "planned_break_min", False) or 0.0
    if br < 0 or br > (e - s).total_seconds() / 60:
        raise Reject("planned_break_min must be between 0 and the shift length")
    return {"key": f_key(row, "key"), "line_key": _equip(row, v, "line_key", "line"), "start": s, "end": e, "planned_break_min": br}


def c_state(row: dict, v: VCtx) -> dict:
    s, e = _span(row)
    st = f_str(row, "state").lower()
    if st not in ("running", "stopped"):
        raise Reject("state must be running or stopped")
    return {"equipment_key": _equip(row, v, kind="machine"), "start": s, "end": e, "state": st, "reason": f_str(row, "reason", False)}


def c_quality(row: dict, v: VCtx) -> dict:
    total, good = f_int(row, "total"), f_int(row, "good")
    assert total is not None and good is not None
    if total < 0 or good < 0:
        raise Reject("counts cannot be negative")
    if good > total:
        raise Reject("good units exceed total units")
    sk = f_key(row, "shift_key")
    if sk not in v.shifts:
        raise Reject(f"unknown shift '{sk}'")
    return {"equipment_key": _equip(row, v, kind="machine"), "shift_key": sk, "total": total, "good": good,
            "independent": f_bool(row, "independent")}


def c_work_order(row: dict, v: VCtx) -> dict:
    s, e = _span(row)
    return {"key": f_key(row, "key"), "equipment_key": _equip(row, v), "kind": f_str(row, "kind"), "status": f_str(row, "status"),
            "start": s, "end": e, "technician_key": f_key(row, "technician_key", False) or None, "summary": f_str(row, "summary", False)}


def c_part(row: dict, v: VCtx) -> dict:
    qty, on_hand = f_int(row, "qty_required", False), f_int(row, "on_hand", False)
    qty = 1 if qty is None else qty
    on_hand = 0 if on_hand is None else on_hand
    if qty < 1 or on_hand < 0:
        raise Reject("qty_required must be at least 1 and on_hand cannot be negative")
    cost = f_float(row, "unit_cost", False)
    if cost is not None and cost < 0:
        raise Reject("unit_cost cannot be negative")
    return {"sku": f_key(row, "sku"), "name": f_str(row, "name"), "equipment_key": _equip(row, v), "qty_required": qty, "on_hand": on_hand,
            "eta": f_dt(row, "eta", False), "supplier": f_str(row, "supplier", False), "unit_cost": cost}


def c_technician(row: dict, v: VCtx) -> dict:
    s, e = _span(row)
    return {"key": f_key(row, "key"), "name": f_str(row, "name"), "qualification": f_str(row, "qualification"), "start": s, "end": e}


def c_commitment(row: dict, v: VCtx) -> dict:
    units = f_int(row, "units_due")
    if units is None or units < 0:
        raise Reject("units_due cannot be negative")
    return {"key": f_key(row, "key"), "equipment_key": _equip(row, v, kind="machine"), "units_due": units, "due_at": f_dt(row, "due_at"),
            "customer": f_str(row, "customer", False)}


def c_slot(row: dict, v: VCtx) -> dict:
    s, e = _span(row)
    return {"key": f_key(row, "key"), "equipment_key": _equip(row, v, kind="machine"), "start": s, "end": e,
            "qualification": f_str(row, "qualification", False), "part_sku": f_key(row, "part_sku", False), "deadline": f_dt(row, "deadline", False)}


SPECS: dict[str, Spec] = {s.name: s for s in [
    Spec("equipment", m.Equipment, lambda r: (r["key"],), c_equipment, description="Plant, line and machine hierarchy",
         columns="key,name,kind,parent_key,position,ideal_cycle_min,valid_from,valid_to"),
    Spec("sensors", m.Sensor, lambda r: (r["key"],), c_sensor, description="Sensors and their units",
         columns="key,equipment_key,quantity,unit,sample_interval_s,fixed_limit"),
    Spec("readings", m.Reading, lambda r: (r["sensor_key"], r["ts"]), c_reading, description="Sensor stream",
         columns="sensor_key,ts,value,unit"),
    Spec("shifts", m.Shift, lambda r: (r["key"],), c_shift, description="Shift calendar", columns="key,line_key,start,end,planned_break_min"),
    Spec("machine_states", m.MachineState, lambda r: (r["equipment_key"], r["start"]), c_state, description="Running and stopped intervals",
         columns="equipment_key,start,end,state,reason"),
    Spec("quality_counts", m.QualityCount, lambda r: (r["equipment_key"], r["shift_key"]), c_quality, description="Total and good units per shift",
         columns="equipment_key,shift_key,total,good,independent"),
    Spec("work_orders", m.WorkOrder, lambda r: (r["key"],), c_work_order, description="Existing work orders",
         columns="key,equipment_key,kind,status,start,end,technician_key,summary"),
    Spec("parts", m.Part, lambda r: (r["sku"],), c_part, versioned=True, description="Spare stock and arrival dates",
         columns="sku,name,equipment_key,qty_required,on_hand,eta,supplier,unit_cost"),
    Spec("technicians", m.Technician, lambda r: (r["key"], r["start"]), c_technician, description="Technician availability windows",
         columns="key,name,qualification,start,end"),
    Spec("commitments", m.Commitment, lambda r: (r["key"],), c_commitment, description="Production commitments",
         columns="key,equipment_key,units_due,due_at,customer"),
    Spec("slots", m.Slot, lambda r: (r["key"],), c_slot, description="Candidate inspection windows",
         columns="key,equipment_key,start,end,qualification,part_sku,deadline"),
]}


# ---- parsing ---------------------------------------------------------------------------------------
def parse_content(content: bytes, filename: str) -> list[dict]:
    st = get_settings()
    if len(content) > st.max_upload_bytes:
        raise ImportError_(f"file is larger than the {st.max_upload_bytes} byte limit")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportError_("file is not UTF-8 text") from None
    rows: list[dict]
    if filename.lower().endswith(".json") or text.lstrip().startswith("["):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            raise ImportError_("file is not valid JSON") from None
        if not isinstance(data, list) or any(not isinstance(r, dict) for r in data):
            raise ImportError_("JSON must be a list of objects")
        rows = [{str(k)[:60].strip().lower(): (v if isinstance(v, str | int | float | bool) or v is None else str(v)[:600])
                 for k, v in r.items()} for r in data]
    else:
        csv.field_size_limit(st.max_field_chars * 4)
        try:
            reader = csv.DictReader(io.StringIO(text))
            rows = []
            for r in reader:
                rows.append({(k or "").strip().lower(): v for k, v in r.items() if k is not None})
                if len(rows) > st.max_rows:
                    break
        except csv.Error as exc:
            raise ImportError_(f"CSV could not be read: {exc}") from None
    if len(rows) > st.max_rows:
        raise ImportError_(f"file has more than {st.max_rows} rows")
    if not rows:
        raise ImportError_("file has no data rows")
    return rows


def _vctx(db: Session, ws_id: str) -> VCtx:
    eq = {k: kind for k, kind in db.execute(select(m.Equipment.key, m.Equipment.kind).where(m.Equipment.workspace_id == ws_id))}
    se = {k: (q, u) for k, q, u in db.execute(select(m.Sensor.key, m.Sensor.quantity, m.Sensor.unit).where(m.Sensor.workspace_id == ws_id))}
    sh = set(db.execute(select(m.Shift.key).where(m.Shift.workspace_id == ws_id)).scalars())
    return VCtx(eq, se, sh)


def _jsonable(clean: dict) -> dict:
    return {k: (_iso(v) if isinstance(v, datetime) else v) for k, v in clean.items()}


def _existing(db: Session, ws_id: str, spec: Spec, cleans: list[dict]) -> dict[tuple, dict]:
    """Current database records for this dataset, keyed like the batch rows."""
    q: Any = select(spec.model).where(spec.model.workspace_id == ws_id)  # type: ignore[attr-defined]
    if spec.name == "readings":
        keys = {c["sensor_key"] for c in cleans}
        if not keys:
            return {}
        lo, hi = min(c["ts"] for c in cleans), max(c["ts"] for c in cleans)
        q = q.where(m.Reading.sensor_key.in_(keys), m.Reading.ts >= lo, m.Reading.ts <= hi)
    if spec.versioned:
        q = q.order_by(m.Part.id)
    out: dict[tuple, dict] = {}
    cols = None
    for obj in db.execute(q).scalars():
        if cols is None:
            cols = [c for c in cleans[0]] if cleans else []
        rec = {c: getattr(obj, c) for c in cols}
        out[spec.key(rec)] = rec
    return out


def validate_batch(db: Session, batch: m.ImportBatch) -> dict:
    """(Re)classifies every row of a batch that is not committed. Returns stats."""
    spec = SPECS[batch.dataset]
    v = _vctx(db, batch.workspace_id)
    rows = list(db.execute(select(m.RawRow).where(m.RawRow.batch_id == batch.id).order_by(m.RawRow.line_no)).scalars())
    cleaned: list[tuple[m.RawRow, dict]] = []
    for r in rows:
        try:
            clean = spec.clean(r.corrected or r.raw, v)
        except Reject as exc:
            r.status, r.reason = "rejected", str(exc)
            continue
        cleaned.append((r, clean))
        # make rows of this batch visible to later rows (hierarchies inside one file)
        if spec.name == "equipment":
            v.equipment[clean["key"]] = clean["kind"]
    if spec.name == "equipment":  # parents may appear after children in the file
        for r, clean in list(cleaned):
            if clean["parent_key"] and clean["parent_key"] not in v.equipment:
                r.status, r.reason = "rejected", f"unknown parent '{clean['parent_key']}'"
                cleaned.remove((r, clean))
    existing = _existing(db, batch.workspace_id, spec, [c for _, c in cleaned])
    seen: dict[tuple, tuple[int, dict]] = {}
    for r, clean in cleaned:
        k = spec.key(clean)
        if k in seen:
            first_line, first = seen[k]
            if first == clean:
                r.status, r.reason = "duplicate", f"same as line {first_line}"
            else:
                r.status, r.reason = "rejected", f"conflicts with line {first_line} (same key, different values)"
            continue
        seen[k] = (r.line_no, clean)
        if k in existing:
            if existing[k] == clean:
                r.status, r.reason = "duplicate", "already imported"
                continue
            if not spec.versioned:
                r.status, r.reason = "rejected", "conflicts with an existing record (revert that batch or correct this row)"
                continue
        r.status, r.reason = "accepted", ""
    stats = {"rows": len(rows)}
    for s in ("accepted", "rejected", "duplicate"):
        stats[s] = sum(1 for r in rows if r.status == s)
    stats["corrected"] = sum(1 for r in rows if r.corrected)
    batch.stats = stats
    return stats


def preview(db: Session, ws_id: str, user_id: str, dataset: str, filename: str, content: bytes, source: str = "upload") -> m.ImportBatch:
    if dataset not in SPECS:
        raise ImportError_(f"unknown dataset '{dataset}'")
    rows = parse_content(content, filename)
    batch = m.ImportBatch(workspace_id=ws_id, dataset=dataset, filename=re.sub(r"[^A-Za-z0-9_.\- ]", "_", filename)[:200] or "upload",
                          sha256=hashlib.sha256(content).hexdigest(), original=content, source=source, created_by=user_id)
    db.add(batch)
    db.flush()
    db.add_all([m.RawRow(workspace_id=ws_id, batch_id=batch.id, line_no=i + 1, raw=r, status="rejected") for i, r in enumerate(rows)])
    db.flush()
    validate_batch(db, batch)
    return batch


def commit(db: Session, batch: m.ImportBatch) -> dict:
    if batch.status == "committed":
        return batch.stats
    spec = SPECS[batch.dataset]
    validate_batch(db, batch)
    v = _vctx(db, batch.workspace_id)
    objs = []
    for r in db.execute(select(m.RawRow).where(m.RawRow.batch_id == batch.id, m.RawRow.status == "accepted").order_by(m.RawRow.line_no)).scalars():
        clean = spec.clean(r.corrected or r.raw, v)
        if spec.name == "equipment":
            v.equipment[clean["key"]] = clean["kind"]
        extra = {"raw_row_id": r.id} if spec.name == "readings" else {}
        objs.append(spec.model(workspace_id=batch.workspace_id, batch_id=batch.id, **clean, **extra))
    db.add_all(objs)
    batch.status = "committed"
    bump(db, batch.workspace_id)
    db.flush()
    return batch.stats


def revert(db: Session, batch: m.ImportBatch) -> None:
    """Removes everything derived from the batch. The original file and raw rows stay."""
    if batch.status != "committed":
        return
    spec = SPECS[batch.dataset]
    db.execute(delete(spec.model).where(spec.model.batch_id == batch.id))  # type: ignore[attr-defined]
    batch.status = "reverted"
    bump(db, batch.workspace_id)
    db.flush()


def reprocess(db: Session, batch: m.ImportBatch) -> dict:
    revert(db, batch)
    batch.status = "previewed"
    return commit(db, batch)


def bump(db: Session, ws_id: str) -> None:
    ws = db.get(m.Workspace, ws_id)
    if ws is not None:
        ws.data_version = (ws.data_version or 0) + 1


def ingest_rows(db: Session, ws_id: str, user_id: str, dataset: str, rows: list[dict], source: str, filename: str | None = None) -> m.ImportBatch:
    """Programmatic entry (synthetic generator, manual edits) through the SAME preview/commit path."""
    content = json.dumps(rows, default=str, sort_keys=True).encode()
    batch = preview(db, ws_id, user_id, dataset, filename or f"{dataset}.json", content, source=source)
    commit(db, batch)
    return batch


def batch_counts(db: Session, ws_id: str) -> int:
    return db.execute(select(func.count()).select_from(m.ImportBatch).where(m.ImportBatch.workspace_id == ws_id)).scalar_one()
