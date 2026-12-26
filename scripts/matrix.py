"""Requirements register -> docs/requirements.json and docs/REQUIREMENTS_MATRIX.md, with computed counts.
Usage: python scripts/matrix.py
Columns: id, section, priority, requirement, implementation, verification, environment, evidence, test, limitation.
implementation: implemented | partial | missing      verification: pass | fail | not run | blocked
A requirement counts as VERIFIED only when implementation == implemented AND verification == pass."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A, B_, API, UI = "tests/test_acceptance.py", "tests/test_browser.py", "synthetic fixture, API in-process", "synthetic fixture, real server + Chrome"
R = [
 # --- 1 product
 ("P-01", "1", "core", "Planner aligns anomaly evidence, commitments, technician availability and spare stock", "implemented", "pass", API, "backend/titan/domain/solver.py, analysis.py:build_problem", "tests/test_domain.py::test_solver_*", ""),
 ("P-02", "1", "critical", "Show how a delayed spare changes the feasible schedule", "implemented", "pass", UI, "analysis.plan_report (before/after), frontend PlannerPage", f"{A}::test_titan01*, {B_}::test_acceptance_flow_ui_to_export", ""),
 ("P-03", "1", "core", "First session: one decision, its evidence, an editable assumption, an export", "implemented", "pass", UI, "frontend LinePage/PlannerPage/WorkOrderPage", f"{B_}::test_acceptance_flow_ui_to_export", ""),
 ("P-04", "1", "enhancement", "Show why a human returns on a second day", "partial", "not run", "n/a", "saved runs, review history, stale banner", "", "No multi-day trend, digest or notification. Only one shift is planned at a time."),
 ("P-05", "1", "critical", "Fresh workspace and isolated demo workspace; never seed customer accounts", "implemented", "pass", API, "demo.py:seed (refuses non-demo), api.register", "tests/test_ingest.py::test_fresh_workspace_is_empty*", ""),
 # --- 2 competition
 ("C-01", "2", "core", "docs/competition.md: date, URL, observed capability, limits, difference, reproducible comparison test", "partial", "not run", "public web pages", "docs/competition.md", "", "The cited IBM page could not be fetched (client error); other IBM pages were used. No hands-on competitor test."),
 ("C-02", "2", "core", "No invented superiority, testimonials, usage statistics or ROI", "implemented", "pass", "manual review (self-audited)", "README.md, docs/competition.md, docs/BENCHMARK.md", "manual", "Self-audited only."),
 # --- 3 domain
 ("D-01", "3", "core", "Ingest sensor streams, hierarchy, work orders, shifts, quality counts, parts", "implemented", "pass", API, "backend/titan/ingest.py:SPECS (11 datasets)", "tests/test_ingest.py", ""),
 ("D-02", "3", "core", "Align time windows and units", "implemented", "pass", API, "domain/telemetry.py", "tests/test_domain.py::test_units*, test_gap_detection*", "Timestamps with a UTC offset are rejected rather than converted."),
 ("D-03", "3", "critical", "Detect missing telemetry and keep it separate from anomalies", "implemented", "pass", API, "telemetry.find_gaps, anomaly._ewma (restart after gap)", f"{A}::test_titan01*, tests/test_domain.py::test_anomaly*", ""),
 ("D-04", "3", "critical", "OEE factors; zero planned time is undefined", "implemented", "pass", API, "domain/oee.py", "tests/test_domain.py::test_oee*, " + A + "::test_boundary_zero*", ""),
 ("D-05", "3", "core", "Time-split anomaly baseline", "implemented", "pass", API, "domain/anomaly.py, analysis.telemetry_report (history < shift start)", "tests/test_domain.py::test_anomaly*", "Median/MAD baseline on one signal; no multivariate or seasonal model."),
 ("D-06", "3", "core", "Constraint solver for proposed inspection windows", "implemented", "pass", API, "domain/solver.py", "tests/test_domain.py::test_solver_*", "Own exhaustive finite-domain solver, not a general CP library. Technician choice is first-fit."),
 ("D-07", "3", "core", "Versioned relational model and migrations", "implemented", "pass", "SQLite", "backend/titan/models.py, migrations/versions/0001_schema_v1.py", "tests/test_workflow.py::test_migrations_match_the_models", "One revision so far; no upgrade path between versions has been exercised."),
 ("D-08", "3", "core", "Keys, units, required fields, validity intervals, source of each derived value", "partial", "not run", "n/a", "models.py docstring, Fact.source, oee_inputs.sources", "", "Equipment validity intervals are stored and validated but not applied when selecting records."),
 ("D-09", "3", "core", "Ingestion preview, corrections, duplicates, rejected-row reasons, provenance, reversible reprocessing", "implemented", "pass", API, "ingest.py preview/commit/revert/reprocess", "tests/test_ingest.py::test_preview_explains*, test_revert_and_reprocess*", ""),
 ("D-10", "3", "core", "Originals stored separately from transformations", "implemented", "pass", API, "ImportBatch.original, RawRow.raw/corrected", "tests/test_ingest.py::test_preview_explains*", ""),
 ("D-11", "3", "core", "Typed boundary: observed, calculated, suggested, human decision", "implemented", "pass", API, "models.Fact.kind, agents/tools.py Tool.kind", "tests/test_ask.py::test_policy_tool_selection*, tests/test_workflow.py::test_approval_is_bound*", ""),
 ("D-12", "3", "core", "Calculate in code; round only at presentation", "implemented", "pass", API, "oee.py (Fraction), oee.pct", "tests/test_domain.py::test_oee_is_exact*", ""),
 # --- 4 agents
 ("G-01", "4", "core", "Four logical roles with typed inputs, tool permissions, output schemas, stop conditions, shared run id", "partial", "pass", API, "agents/tools.py ROLES/Toolbox, runs.py", "tests/test_runs.py::test_role_tool_allowlist_and_budget", "Tool arguments are typed; step OUTPUTS are plain dictionaries without a declared schema."),
 ("G-02", "4", "core", "Deterministic functions for checks and arithmetic; model only for ambiguity", "implemented", "pass", API, "agents/tools.py, agents/verifier.py", "tests/test_ask.py::test_verifier_challenges*", ""),
 ("G-03", "4", "core", "Sample trace: decision, tool, sanitised parameters, result, evidence refs, duration, cost", "implemented", "pass", "generated from a real offline run", "docs/SAMPLE_TRACE.md, scripts/make_samples.py", "tests/test_runs.py::test_crash_after*", ""),
 ("G-04", "4", "critical", "Never expose hidden reasoning", "implemented", "pass", "code inspection + mocked provider", "agents/ask.py SYSTEM prompt (one-sentence 'why' only)", "tests/test_ask.py::test_model_loop*", "Whether a live model leaks reasoning into the 'why' field is untested."),
 ("G-05", "4", "critical", "Decision support only: no equipment control, no safeguard override, no hazardous repair instructions, no remaining-life estimates", "implemented", "pass", API, "agents/verifier.py _BOUNDARY, drafts.BOUNDARY", "tests/test_ask.py::test_verifier_rules, tests/test_workflow.py::test_no_endpoint_can_actuate_equipment", "Boundary check is pattern based; a paraphrase could get past it."),
 ("G-06", "4", "critical", "Offline mode: real rules and algorithms, no external requests", "implemented", "pass", "sockets blocked in test", "whole offline path", "tests/test_ask.py::test_offline_path_makes_no_network_request_at_all", ""),
 ("G-07", "4", "core", "Assisted mode proposes actions and previews the diff", "implemented", "pass", API + " / mocked provider", "actions.py:propose, frontend ActionPreview", "tests/test_workflow.py::test_proposed_action_shows_a_diff*", ""),
 ("G-08", "4", "core", "Bounded automation: only allowlisted, reversible internal steps under workspace policy", "implemented", "pass", API, "actions.AUTO_ELIGIBLE, api.patch_workspace", "tests/test_workflow.py::test_bounded_mode*", "One eligible step exists (changing a draft's window)."),
 ("G-09", "4", "core", "Surface unavailable functions honestly", "implemented", "pass", UI, "providers.status, SettingsPage", f"{B_}::test_empty_denied_partial_offline_and_retry_states", ""),
 ("G-10", "4", "core", "Switching mode preserves validated work and rechecks pending actions", "implemented", "pass", API, "actions.recheck", "tests/test_workflow.py::test_mode_switch*", ""),
 ("G-11", "4", "critical", "Approval bound to input hash, action, reviewer, expiry; invalidated when data changes", "implemented", "pass", API + "; " + UI, "drafts.py refresh/review, analysis.input_hash", "tests/test_workflow.py::test_approval_*, " + B_ + "::test_acceptance_flow*", ""),
 # --- 5 UI
 ("U-01", "5", "core", "Production-line schematic over synchronised sensor strips", "implemented", "pass", UI, "frontend/src/LinePage.tsx Strips", f"{B_}::test_acceptance_flow*", ""),
 ("U-02", "5", "core", "Select a machine to reveal cycle losses", "implemented", "pass", UI, "LinePage Losses", f"{B_}::test_keyboard_operation*", ""),
 ("U-03", "5", "core", "Drag a proposed inspection across the shift calendar; conflicts inline", "implemented", "pass", UI, "LinePage Calendar, POST /plan/evaluate", f"{B_}::test_pointer_drag*", "Fixed 60 minute proposal, 15 minute snap."),
 ("U-04", "5", "core", "Accessible schedule table", "implemented", "pass", UI, "LinePage schedule-table", f"{B_}::test_acceptance_flow*", ""),
 ("U-05", "5", "enhancement", "Blueprint initially", "implemented", "pass", UI, "theme/tokens.ts DEFAULT_THEME, styles.css defaults", "frontend defaults.test.ts", ""),
 ("U-06", "5", "core", "Own IA: demo entry, import, saved runs, evidence, review history, settings, role-appropriate exports", "implemented", "pass", UI, "frontend/src/pages.tsx, App.tsx", f"{B_}::test_mobile_layout_390, test_acceptance_flow*", "'Connect' to a live source system does not exist; import is file based."),
 ("U-07", "5", "enhancement", "Workspace switcher", "implemented", "not run", "n/a", "App.tsx (shown with more than one workspace)", "", "No test creates a second workspace through the UI."),
 ("U-08", "5", "core", "Context-aware Ask panel: suggested questions per selected record, evidence links, preview before any change", "implemented", "pass", UI, "frontend/src/Ask.tsx, agents/ask.py", f"{B_}::test_ask_two_contrasting_runs*", ""),
 ("U-09", "5", "critical", "Presenter view hides sensitive details at the API boundary", "implemented", "pass", API + "; " + UI, "drafts.redact_value, security.Ctx.redact", "tests/test_permissions.py::test_presenter_view_is_redacted*", "Redaction is by field name; a sensitive value typed into a free-text note would not be caught."),
 ("U-10", "5", "core", "Six presets with the specified swatches", "implemented", "pass", UI, "theme/tokens.ts PRESETS", f"frontend tokens.test.ts, {B_}::test_theme_matrix*", ""),
 ("U-11", "5", "core", "Light and dark variants of every preset through semantic tokens", "implemented", "pass", UI, "theme/tokens.ts derive", "frontend tokens.test.ts (24 variants)", "Non-native variants are derived by rule, not designed by hand."),
 ("U-12", "5", "core", "System mode, high contrast, three densities, motion levels, type size, validated custom accent", "implemented", "pass", UI, "theme/Studio.tsx, apply.ts", f"{B_}::test_theme_persists*, test_reduced_motion*", "Spacious density and type size are not individually asserted."),
 ("U-13", "5", "enhancement", "Theme covers chart palettes, patterns, tooltips, tables, dialogs, code blocks and exports", "partial", "pass", UI, "styles.css, tokens --c1..5", f"{B_}::test_theme_matrix*", "Exported HTML/CSV use one fixed neutral print style and do not follow the theme."),
 ("U-14", "5", "core", "Personal choices persist over workspace defaults", "implemented", "pass", API, "api.put_theme, App.tsx", "tests/test_workflow.py::test_theme_preferences*", ""),
 ("U-15", "5", "core", "Temporary preview, undo, reset, versioned JSON import/export with strict validation", "implemented", "pass", UI, "theme/Studio.tsx, themes.py, tokens.validateTheme", f"{B_}::test_theme_persists*, frontend tokens.test.ts", ""),
 ("U-16", "5", "core", "No flash of the wrong theme on reload", "implemented", "pass", UI, "frontend/public/theme-boot.js", f"{B_}::test_theme_persists* (app bundle blocked)", ""),
 ("U-17", "5", "core", "Key interaction visible in the first viewport", "partial", "pass", "manual check of 1440x900 capture", "docs/screenshots/1440_01_line_before_delay.png", "manual", "True at 1440x900. At 390 px the calendar is below the fold."),
 ("U-18", "5", "core", "Animate real state changes only; no decorative delays or fictional agent activity", "implemented", "pass", UI + " + code inspection", "LinePage RunPanel (rows change only on server events)", f"{B_}::test_switching_every_preset*", "Runs finish in well under a second, so there is little to see."),
 ("U-19", "5", "core", "Theme switch preserves selection, filters, scroll, unsaved edits and running tasks", "implemented", "pass", UI, "apply.ts (CSS variables only)", f"{B_}::test_switching_every_preset_during_a_run_preserves_state", ""),
 ("U-20", "5", "core", "Keyboard use, visible focus, non-colour status cues, chart data tables", "implemented", "pass", UI, "LinePage (slider role, data table), styles.css :focus-visible", f"{B_}::test_keyboard_operation*", "No screen-reader session was run."),
 ("U-21", "5", "core", "4.5:1 contrast for normal text", "implemented", "pass", UI, "tokens.ensure", f"frontend tokens.test.ts; {B_}::test_theme_matrix* (rendered text, 12 variants + high contrast)", "Rendered check covers the work order and settings pages, not every page in every variant."),
 ("U-22", "5", "core", "Touch targets", "partial", "pass", UI, "styles.css (pointer: coarse rules)", f"{B_}::test_keyboard_operation* (24 px minimum)", "44 px targets apply on coarse pointers by CSS; never checked on a touch device."),
 ("U-23", "5", "core", "Verified at 390, 768 and 1440 px", "implemented", "pass", UI, "docs/screenshots/", f"{B_}::test_acceptance_flow* [390, 768, 1440], test_mobile_layout_390", "Wide tables scroll sideways inside their panel at 390 px."),
 ("U-24", "5", "core", "Empty, loading, partial, stale, denied, offline and retry states", "implemented", "pass", UI, "App.tsx, pages.tsx State", f"{B_}::test_empty_denied_partial_offline_and_retry_states", "The loading skeleton exists but is not asserted."),
 # --- 6 acceptance and evaluation
 ("TITAN-01", "6/10", "critical", "OEE 79.17 %, sensor outage, later anomaly, delayed part, infeasible slot removed, proposed work order exported", "implemented", "pass", API + "; " + UI, "see docs/COMPLETION_REPORT section 6", f"{A}::test_titan01*, {B_}::test_acceptance_flow*", ""),
 ("TITAN-02", "6/10", "critical", "Changed evidence: identity check, zero planned undefined, gaps separate, infeasible removed, proposed only, never actuate", "implemented", "pass", API, "", f"{A}::test_titan02*, test_boundary_*", ""),
 ("TITAN-03", "6/10", "critical", "Assisted mode: adaptive bounded investigation with a model, two contrasting runs, verifier challenges", "implemented", "not run", "no provider credentials; mocked provider and deterministic policy only", "agents/ask.py model_investigate", "tests/test_ask.py (*_mock)", "NOT live-verified. The loop, permissions and verifier pass with a scripted test double. Assisted mode with a real model is unverified."),
 ("TITAN-04", "6/10", "critical", "Case through UI, API and export; stale approvals, workspace isolation, theme persistence, reset; boundary enforced", "implemented", "pass", API + "; " + UI, "", f"{B_}::test_acceptance_flow*, tests/test_permissions.py", ""),
 ("E-01", "6", "core", "Fixture created first, expected outputs in an independent test file", "partial", "pass", API, A, A, "The independent test file exists and never feeds the service, but it was written after the engine, not first."),
 ("E-02", "6", "core", "One-click reset, step-through mode, editable alternative input, downloadable result", "implemented", "pass", UI, "api.demo_reset, runs step_mode, PlannerPage scenario", f"{B_}::test_acceptance_flow*, tests/test_runs.py::test_step_through*", ""),
 ("E-03", "6", "critical", "Demo invokes the same service code as real inputs; no hardcoded outcomes", "implemented", "pass", API, "demo.seed -> ingest.ingest_rows", f"{A}::test_expected_values_never_reach_the_runtime, tests/test_ingest.py::test_fresh_workspace*", ""),
 ("E-04", "6", "core", "Two boundary cases, one adversarial input, one missing dependency, one changed-input regression", "implemented", "pass", API, A, f"{A} (9 tests)", ""),
 ("E-05", "6", "critical", "An unauthorised user cannot retrieve a result by guessing an id", "implemented", "pass", API, "security.workspace_ctx, api._one", "tests/test_permissions.py::test_every_workspace_route*, test_own_workspace_cannot_reach*", ""),
 ("E-06", "6", "core", "Measure false alarms per shift, lead time, schedule feasibility, lost planned output vs fixed thresholds", "implemented", "pass", "synthetic benchmark, seed 11", "backend/titan/bench.py, docs/BENCHMARK.md", "docs/verification/09_benchmark.log", "Synthetic ramps only. One of two fault profiles does not support the scheduling benefit."),
 ("E-07", "6", "core", "Publish numerator, denominator, units, sample size, seed, configuration, raw results; identical held-out examples", "implemented", "pass", "synthetic benchmark", "docs/benchmark/results.json", "", ""),
 ("E-08", "6", "core", "Separate synthetic, replayed and live; report regressions and inconclusive results", "implemented", "pass", "manual review", "docs/BENCHMARK.md, trace labels", "", ""),
 ("E-09", "6", "enhancement", "Buyer pilot plan with a success threshold agreed before evaluation", "implemented", "pass", "document", "docs/PILOT_PLAN.md", "manual", "A template: no buyer has agreed to it."),
 # --- 7 engineering
 ("N-01", "7", "core", "Python, FastAPI, Pydantic, SQLAlchemy migrations, SQLite, React + TypeScript", "implemented", "pass", "Linux", "pyproject.toml, frontend/package.json", "docs/verification/*", ""),
 ("N-02", "7", "enhancement", "Optional PostgreSQL", "partial", "not run", "n/a", "TITAN_DB_URL, docker-compose.yml profile", "", "Never run against PostgreSQL."),
 ("N-03", "7", "core", "Runs on Linux", "implemented", "pass", "Linux x86_64, Python 3.13, Node 22", "setup.sh, run_demo.sh", "docs/verification/11_clean_install_linux.log", ""),
 ("N-04", "7", "core", "Runs on Windows 11", "implemented", "blocked", "no Windows machine available", "setup.ps1, run_demo.ps1, push_to_github.bat", "", "Scripts written but never executed. CI lists windows-latest but CI has not run."),
 ("N-05", "7", "core", "Hugging Face adapter first, optional Groq and Ollama, disconnected path", "implemented", "not run", "mocked HTTP transport only", "agents/providers.py", "tests/test_ask.py::test_model_loop*_mock", "No live call to any provider was made."),
 ("N-06", "7", "core", "Model ids, capabilities, limits and pricing configurable; keys server side; unknown prices stay unknown", "implemented", "pass", "mocked provider", "config/models.json, config.py", "tests/test_ask.py::test_provider_status_never_exposes_the_key, test_model_loop*", ""),
 ("N-07", "7", "core", "Timeout, bounded retries, cooldown, cancellation, token and cost ceilings", "partial", "pass", "mocked provider", "providers.Provider.complete, ask.model_investigate", "tests/test_ask.py::test_provider_failure*, test_token_ceiling*", "Ask runs cannot be cancelled by the user. The cost ceiling is untested because configured prices are unknown."),
 ("N-08", "7", "core", "Typed API contracts for intake, validation, execution, progress, cancellation, review, replay, export", "partial", "pass", API, "api.py request models, docs/openapi.json", "tests (all API tests)", "Requests are typed and strict; responses are not declared as schemas in OpenAPI."),
 ("N-09", "7", "core", "Durable run id; event stream with reconnect and sequence deduplication", "implemented", "pass", API + "; " + UI, "runs.emit, api.run_stream, frontend api.followRun", "tests/test_runs.py::test_events_are_sequenced_and_resumable", "A network drop mid-stream is not simulated in the browser."),
 ("N-10", "7", "core", "Checkpoint completed steps; idempotency keys; transactions; interrupted writes", "implemented", "pass", API, "runs._execute, models.Idempotency", "tests/test_runs.py::test_crash_after*, test_a_failing_step*, test_idempotency*", "The crash is simulated in-process, not by killing the server."),
 ("N-11", "7", "critical", "Tenant and role permissions at every endpoint, job, file and export", "implemented", "pass", API, "security.py, api.py", "tests/test_permissions.py (7 tests)", "There is no cache layer to protect. No rate limiting or account lockout."),
 ("N-12", "7", "core", "Untrusted inputs: size and parser limits, sanitised rendering and spreadsheet exports, redacted logs, documented retention", "implemented", "pass", API, "ingest.parse_content, exports.safe_cell, security.redact_text", "tests/test_ingest.py::test_file_limits*, test_hostile_text*, tests/test_permissions.py::test_logs_redact_secrets", "Demo workspaces are purged only at server start."),
 ("N-13", "7", "core", "Self-contained; no private checkout; no publishing, external messages or live operational changes", "implemented", "pass", "clean install with empty environment", "", "docs/verification/11_clean_install_linux.log", "No OMNI adapter was built (none was available)."),
 # --- 8 delivery
 ("V-01", "8", "core", "Scope, architecture diagram, data contracts", "implemented", "pass", "document", "docs/ARCHITECTURE.md", "manual", ""),
 ("V-02", "8", "core", "Unit, integration, permission, provider-failure, replay and browser tests", "implemented", "pass", "Linux", "tests/, frontend/src/theme/*.test.ts", "docs/verification/06, 07, 04", ""),
 ("V-03", "8", "core", "Automated token contrast for all variants; every preset switched during a run; screenshots inspected for overlap", "implemented", "pass", UI, "", f"frontend tokens.test.ts, {B_}::test_switching*, test_mobile_layout_390", "Overlap is asserted automatically for the header, KPI band and line nodes at 390 px; other screenshots were looked at by the author, not all of them."),
 ("V-04", "8", "core", "Clean install with no credentials", "implemented", "pass", "Linux, empty environment", "setup.sh", "docs/verification/11_clean_install_linux.log", ""),
 ("V-05", "8", "core", "Lockfiles, .env.example, synthetic generator, API docs, threat model, test and benchmark reports, screenshots, 90-second demo script", "implemented", "pass", "document", "requirements.lock, frontend/package-lock.json, docs/", "manual", ""),
 ("V-06", "8", "core", "Docker Compose", "implemented", "blocked", "Docker daemon unavailable", "Dockerfile, docker-compose.yml", "", "Never built."),
 ("V-07", "8", "core", "CI for the repository host", "implemented", "not run", "n/a", ".github/workflows/ci.yml", "", "Has never executed: nothing was pushed."),
 ("V-08", "8", "core", "README leads with the buyer decision, a real screenshot, a one-command demo, a measured outcome and limitations", "implemented", "pass", "document", "README.md", "manual", ""),
 ("V-09", "8", "core", "STATUS.md with completed work, open risks and exact resume command", "implemented", "pass", "document", "STATUS.md", "manual", ""),
 # --- 9 design references
 ("X-01", "9", "core", "Three reference images inspected; hierarchy, interactions and information structure used; deviations documented", "implemented", "pass", "manual comparison", "docs/DESIGN_NOTES.md", "manual", "Aesthetic match is the author's judgement."),
 ("X-02", "9", "core", "Single original brand and shared component system", "implemented", "pass", "manual", "App.tsx Logo, styles.css", "manual", ""),
 ("X-03", "9", "critical", "Never render a reference PNG as a screen; every metric, status and animation comes from stored records and system events", "implemented", "pass", API + " + code scan", "frontend/src (no image assets)", f"{A}::test_expected_values_never_reach_the_runtime", ""),
 # --- 10 report
 ("H-01", "10", "critical", "Honest completion report with real evidence; raw outputs kept", "implemented", "pass", "document", "COMPLETION_REPORT.md, docs/verification/", "manual", "Self-audited."),
 ("H-02", "10", "core", "Fresh, independent verification pass", "missing", "not run", "n/a", "", "", "Not done. The report is self-audited; the audit prompt in spec/CLAUDE_INSTRUCTIONS.md is the next step."),
 ("H-03", "10", "enhancement", "Bounded live provider test with real credentials", "missing", "not run", "no credentials supplied", "", "", "No live model call was made."),
 ("H-04", "10", "core", "Requirements register frozen before implementation", "partial", "pass", "document", "scripts/matrix.py", "", "The register was written after implementation, from the specification. It was not frozen first."),
]
COLS = ["id", "section", "priority", "requirement", "implementation", "verification", "environment", "evidence", "test", "limitation"]
rows = [dict(zip(COLS, r, strict=True)) for r in R]
assert len({r["id"] for r in rows}) == len(rows)


def counts(sub: list[dict]) -> dict:
    n = len(sub)
    impl = sum(r["implementation"] == "implemented" for r in sub)
    ver = sum(r["implementation"] == "implemented" and r["verification"] == "pass" for r in sub)
    out = {"N": n, "implemented": impl, "verified": ver, "partial": sum(r["implementation"] == "partial" for r in sub),
           "missing": sum(r["implementation"] == "missing" for r in sub), "failed": sum(r["verification"] == "fail" for r in sub),
           "blocked": sum(r["verification"] == "blocked" for r in sub), "not_run": sum(r["verification"] == "not run" for r in sub)}
    out["implementation_coverage"] = f"{impl}/{n} = {impl / n * 100:.4f}%" if n else "n/a"
    out["verified_coverage"] = f"{ver}/{n} = {ver / n * 100:.4f}%" if n else "n/a"
    return out


summary = {"all": counts(rows), **{p: counts([r for r in rows if r["priority"] == p]) for p in ("critical", "core", "enhancement")}}
(ROOT / "docs" / "requirements.json").write_text(json.dumps({"summary": summary, "requirements": rows}, indent=1), encoding="utf-8")
md = ["# Requirements matrix", "",
      "Generated by `python scripts/matrix.py`; the counts are computed, not typed. Source: `spec/TITAN_MASTER_PROMPT.md` sections 1 to 10.",
      "**Verified** means fully implemented AND its check passed. A mock never verifies a live integration. Partial, missing, blocked and not-run items stay in the denominator.",
      "This register was written after implementation (see H-04).", "",
      "| Scope | N | Implemented | Verified | Partial | Missing | Failed | Blocked | Not run | Implementation coverage | Verified coverage |", "|---|---|---|---|---|---|---|---|---|---|---|"]
for k, c in summary.items():
    md.append(f"| {k} | {c['N']} | {c['implemented']} | {c['verified']} | {c['partial']} | {c['missing']} | {c['failed']} | {c['blocked']} | {c['not_run']} | {c['implementation_coverage']} | {c['verified_coverage']} |")
md += ["", "| ID | § | Priority | Requirement | Implementation | Verification | Environment | Evidence | Test or check | Limitation / next action |", "|---|---|---|---|---|---|---|---|---|---|"]
for r in rows:
    md.append("| " + " | ".join(str(r[c]).replace("|", "\\|") or "-" for c in COLS) + " |")
(ROOT / "docs" / "REQUIREMENTS_MATRIX.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print(json.dumps(summary, indent=1))
