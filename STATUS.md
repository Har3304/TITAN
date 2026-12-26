# STATUS

Last updated: 2026-12-22 (UTC). Working tree only: no git commit exists until `push_to_github` is run.

## Done and verified on Linux
- Domain engine, ingestion, durable runs, review workflow, exports, permissions, offline Ask.
- Web client: three main screens plus import, runs, evidence, review history, settings; six presets in light and dark.
- 68 API tests, 18 browser tests (390 / 768 / 1440 px), 48 client unit tests, lint, types, build, clean install with an empty environment.
- Synthetic benchmark, requirements matrix, completion report.

## Not verified (in priority order)
1. **TITAN-03, critical:** assisted mode with a live model. No credentials were available. Mock and deterministic policy only.
2. Windows 11 (`setup.ps1`, `run_demo.ps1`, `push_to_github.bat` never executed).
3. Docker build, PostgreSQL, GitHub Actions (never run).
4. Independent audit (report is self-audited).

## Open risks
- Benchmark `fast` profile: earlier alarms did not produce schedulable windows (2 of 142).
- Boundary and redaction checks are pattern and field-name based.
- Prototype account system: no rate limiting, lockout or password reset.

## Resume
```bash
./setup.sh && . .venv/bin/activate && pip install -r requirements-dev.txt && scripts/verify.sh
```

Continuation prompt for the first unverified critical item:

> In the TITAN repository, verify TITAN-03 with a real model. Put a provider key in an untracked `.env` (`TITAN_LLM_PROVIDER=huggingface`, `HF_TOKEN=…`), set real prices in `config/models.json` or leave them null, start the server, open the demo, set mode to Assisted in Settings, and ask “Which slot remains feasible after the delay?” before and after delaying the spare to 15:00. Save both traces (tools requested, sanitised arguments, token usage, latency, cost or "unknown", verifier challenges) to `docs/verification/13_live_provider.md`, keep the spend under the configured ceiling, never print the key, and update TITAN-03, N-05 and H-03 in `scripts/matrix.py` with what actually happened, including failures.
