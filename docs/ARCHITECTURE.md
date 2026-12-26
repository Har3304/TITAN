# Scope, architecture and data contracts

## Scope
One buyer decision: which inspection window remains feasible for a machine in a shift, given anomaly evidence, production commitments, technician availability and spare stock, and what each window costs in planned output. Out of scope: equipment control, repair procedures, remaining-life prediction, multi-shift optimisation, live connectors.

## Architecture

```mermaid
flowchart LR
  subgraph Client["React + TypeScript client"]
    UI[Line · Planner · Work order · Import · Runs · Evidence · Reviews · Settings]
    Theme[Token derivation + boot script]
  end
  subgraph API["FastAPI (backend/titan/api.py)"]
    Sec[security.py: session, membership, role, presenter redaction]
    Ing[ingest.py: preview → correct → commit → revert/reprocess]
    Ana[analysis.py: loads records, calls domain]
    Run[runs.py: checkpointed steps, sequenced events]
    Ask[agents/ask.py: policy or model loop → verifier]
    Rev[drafts.py + actions.py: proposals, review, staleness]
    Exp[exports.py: JSON / CSV / HTML]
  end
  subgraph Domain["Pure functions (backend/titan/domain)"]
    OEE[oee.py] --- Tel[telemetry.py] --- Ano[anomaly.py] --- Sol[solver.py]
  end
  DB[(SQLite or PostgreSQL via SQLAlchemy + Alembic)]
  LLM[[Optional provider: Hugging Face · Groq · Ollama · replay]]
  UI -->|Bearer token, JSON, SSE| Sec --> Ing & Ana & Run & Ask & Rev & Exp
  Ana --> Domain
  Run --> Ana
  Ask --> Ana
  Ask -.assisted mode only, with workspace consent.-> LLM
  Ing & Ana & Run & Rev --> DB
```

Request path: every workspace route resolves the caller's membership first (`security.workspace_ctx`); a non-member gets 404. Every query filters by `workspace_id`.

Run path: `POST /runs` returns a durable id at once. A worker thread executes four steps (monitor, diagnostic, planner, quality reviewer). Each step commits its output, evidence, trace and events in one transaction, which is the checkpoint. Events carry a per-run sequence number; clients reconnect with `?after=<seq>`.

## Typed boundary
Every evidence record (`facts`) has exactly one kind:

| Kind | Meaning | Examples |
|---|---|---|
| observed | Stored as imported | part status, work orders, technician windows, commitments |
| calculated | Deterministic function of observed data | OEE, telemetry gaps, sensor window statistics, slot feasibility |
| suggested | Output of a statistical model or a recommendation rule | anomaly windows, recommended window, draft request |
| decision | A human's recorded choice | approval or rejection |

## Data contracts (schema version 1, `backend/titan/models.py`)
Conventions: all business rows carry `workspace_id`; imported rows carry `batch_id`; timestamps are plant-local without offset; durations in minutes.

| Table | Key | Required fields | Units / notes | Source of derived values |
|---|---|---|---|---|
| equipment | (workspace, key) | key, name, kind; parent_key unless plant | ideal_cycle_min in minutes per unit; valid_from/valid_to stored, not yet applied | imported |
| sensors | (workspace, key) | key, equipment_key, quantity, unit | unit stored canonical: mm/s, degC, kPa, A, rpm; fixed_limit converted | imported |
| readings | (workspace, sensor_key, ts) | sensor_key, ts, value | `value` canonical, `value_in` + `unit_in` as received, `raw_row_id` | `telemetry.to_canonical` |
| shifts | (workspace, key) | key, line_key, start, end | planned minutes = length − planned_break_min | imported |
| machine_states | (equipment_key, start) | equipment_key, start, end, state | running or stopped | imported |
| quality_counts | (workspace, equipment_key, shift_key) | total, good | whole units; `independent` flag | imported |
| parts | versioned by id per sku | sku, name, equipment_key | newest row is current; reverting a batch restores the previous | imported or manual edit (own batch) |
| technician_windows | (key, start) | key, name, qualification, start, end | | imported |
| commitments | (workspace, key) | units_due, due_at | good units | imported |
| slots | (workspace, key) | key, equipment_key, start, end | optional qualification, part_sku, deadline | imported or manual edit |
| import_batches / raw_rows | id | dataset, sha256, original bytes / raw row | original and raw never modified; `corrected` beside `raw` | upload |
| runs / run_steps / run_events / traces / facts | id; (run, name); (run, seq) | | `input_hash` fingerprints every planning input | runs.py |
| drafts / approvals / pending_actions | id | approval: action, reviewer, decision, input_hash, expires_at | invalidated when the current input hash differs or it expires | drafts.py |

Derived quantities and where they are computed: OEE and losses `domain/oee.py` (exact rationals, rounded only in `oee.pct`); gaps `telemetry.find_gaps`; anomaly windows `anomaly.detect` on a baseline fitted only on samples before the shift; feasibility and lost output `solver.evaluate`; input fingerprint `analysis.input_hash`.

## Agent roles
| Role | Tools allowed | Budget | Stop condition |
|---|---|---|---|
| monitor | list_telemetry_gaps, detect_anomalies | 4 | both classifications produced, or no sensors |
| diagnostic | get_sensor_window, get_recent_work_orders | 10 | at most three anomalies; no cause, no remaining life, no repair |
| planner | get_part_status, get_technician_availability, get_commitments, evaluate_slots | 6 | every candidate has a verdict; missing data ends the step as blocked |
| quality_reviewer | get_oee, verify_oee (+ internal draft creation) | 4 | after the cross-check; drafts only |
| investigator (Ask) | all read-only tools | 8 | budget, token or cost ceiling, or a verified final answer |

Tools take no workspace, machine or shift argument: the scope is fixed by the run.
