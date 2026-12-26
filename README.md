# TITAN · maintenance window planner

**The decision:** a spare part is late. Which inspection window still works, and what does it cost in planned output?

TITAN lines up anomaly evidence, production commitments, technician availability and spare stock for one shift, removes the windows that no longer work, and prepares a proposed work order for a qualified operator to approve. It is decision support only: it never controls equipment, never overrides a safeguard, and gives no repair procedure or remaining-life estimate.

![Inspection planner after the spare is delayed: window A removed, window B kept for review](docs/screenshots/1440_02_planner_after_delay.png)

*Actual capture of the running application (synthetic demo data), taken by the browser test suite.*

## One-command demo

```bash
./run_demo.sh          # Linux / macOS. First run installs everything, then serves http://localhost:8000
```
```powershell
.\run_demo.ps1         # Windows 11 (PowerShell). Written but NOT yet run on Windows: see limitations
```

Needs Python 3.11+ and Node 20+. No API keys, no paid services, no GPU. Open the page and choose **Open the demo workspace**.

What to do in the demo (90 seconds: `docs/DEMO_SCRIPT.md`):

1. **Production line**: OEE 79.17 % for the press, a sensor gap 10:00–10:15, a later anomaly, two open windows. Press **Run analysis**.
2. **Inspection planner**: change the spare's arrival to 15:00. Preview the effect, apply it. Window A is removed, window B stays.
3. **Run analysis again**, open **Work order**, send it for review, switch persona to *Qualified operator*, approve, export.
4. Change the arrival again: the approval is invalidated and export is blocked until a fresh analysis.

## Measured outcome (synthetic benchmark, not a plant)

`python -m titan.bench` scores the time-split baseline and a fixed threshold on the same 300 simulated shifts per profile (seed 11). Full table, definitions and raw rows: `docs/BENCHMARK.md`, `docs/benchmark/results.json`.

| Profile (simulated fault ramp) | Metric | Baseline | Fixed threshold |
|---|---|---|---|
| slow | False alarms per shift | 0/300 | 108/300 |
| slow | Faults detected before labelled failure | 136/142 | 27/142 |
| slow | Faults with a feasible planned window | 110/142 | 0/142 |
| fast | Faults detected before labelled failure | 140/142 | 26/142 |
| fast | Faults with a feasible planned window | **2/142** | 0/142 |

Read this carefully: on fast-developing simulated faults the earlier alarm almost never left room to plan a 60-minute inspection. The scheduling benefit is supported only for the slow profile, the generator favours a relative method, and none of this is evidence about a real machine.

## Limitations you should know first

- **Assisted mode with a real model is unverified.** No provider credentials were available. The model loop, tool permissions and verifier are tested only with a scripted stand-in. Offline mode is the verified path.
- **Windows, Docker, PostgreSQL and CI have not been run.** Scripts and files exist; only Linux was exercised.
- **Self-audited.** No independent reviewer has checked this repository. `spec/CLAUDE_INSTRUCTIONS.md` contains the audit prompt.
- One shift at a time, file-based import (no live connector), a small purpose-built constraint solver, and a prototype-grade account system (no rate limiting, no password reset).
- Everything is listed with evidence in `COMPLETION_REPORT.md` and `docs/REQUIREMENTS_MATRIX.md` (96 requirements: 82 implemented, 76 verified).

## Use your own data

Create an account on the start page. Your workspace starts empty and is never seeded with sample records. Go to **Import**, load the datasets in the order shown, preview, correct rejected rows, commit. `python -m titan.synth out_dir` writes example CSV files in the right format.

## Commands

| Task | Command |
|---|---|
| Set up | `./setup.sh` |
| Run | `./run_demo.sh` |
| All checks, logs kept in `docs/verification/` | `. .venv/bin/activate && pip install -r requirements-dev.txt && scripts/verify.sh` |
| API tests only | `python -m pytest --ignore=tests/test_browser.py` |
| Browser tests (needs Chrome and a built client) | `python -m pytest tests/test_browser.py` |
| Benchmark | `python -m titan.bench` |
| Regenerate matrix, sample trace, OpenAPI | `python scripts/matrix.py && python scripts/make_samples.py` |
| Docker (unverified) | `docker compose up --build` |
| Push to GitHub | `./push_to_github.sh https://github.com/<you>/<repository>.git` (see `PUSH_TO_GITHUB.md`) |

Optional model provider: copy `.env.example` to `.env` and set `TITAN_LLM_PROVIDER` and the key. Keys stay on the server. `.env` is ignored by git.

## Where things are

- `backend/titan/domain/` pure arithmetic: OEE, telemetry gaps, anomaly baseline, constraint solver
- `backend/titan/` ingestion, runs, agents, review, exports, API · `migrations/` schema
- `frontend/src/` React + TypeScript client · `frontend/src/theme/` six presets, token derivation, contrast tests
- `tests/` API and browser tests · `spec/` the original specification kit, unchanged
- `docs/` architecture, API, threat model, competition, benchmark, pilot plan, screenshots, verification logs
