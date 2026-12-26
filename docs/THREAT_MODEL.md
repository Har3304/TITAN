# Threat model

Scope: the TITAN web application and API as shipped. Prototype grade. This is not a certification.

| Asset | Threat | Mitigation in this build | Test | Residual risk |
|---|---|---|---|---|
| Tenant data | Reading another workspace by guessing an id | Membership resolved first; all queries filter by workspace; non-members get 404; ids are random 128-bit | `tests/test_permissions.py::test_every_workspace_route_refuses_another_tenants_ids`, `test_own_workspace_cannot_reach_foreign_objects_by_id` | No row-level security in the database itself |
| Actions | A role doing more than allowed | Capability check per route (edit, review, admin, export) | `test_role_matrix` | Roles are coarse |
| Approvals | Acting on an approval after inputs changed; self-approval | Approval bound to input hash, action, reviewer, expiry; author cannot review; stale approvals block export | `tests/test_workflow.py::test_approval_*`, `test_author_cannot_review*` | Hash covers planning inputs only |
| Sensitive detail | Leak in presenter view or exports | Server-side redaction by field name for presenter view and read-only roles | `test_presenter_view_is_redacted_at_the_api_boundary` | Free-text notes are not scanned |
| Sessions | Token theft or reuse | Opaque random tokens, stored hashed, expiry, logout; scrypt password hashes | `test_sessions_logout_and_demo_accounts`, `test_expired_session_is_refused` | Token in sessionStorage (readable by injected script); **no rate limiting, lockout, MFA or password reset** |
| Server | Oversized or malformed uploads | Body limit (413), byte, row and field limits, JSON shape checks, CSV field limit | `tests/test_ingest.py::test_file_limits_and_malformed_files` | Parsing is in-process |
| Users | Script injection through imported text | React escapes text; no HTML injection points; CSP `default-src 'self'`; HTML export escaped | `test_hostile_text_is_stored_as_text*`, `test_app_runs_under_its_own_csp` | `style-src 'unsafe-inline'` is allowed |
| Spreadsheet users | Formula injection in CSV export | Cells starting with `= + - @ \| %` are prefixed with `'` | `test_hostile_text*` | |
| Planning integrity | Model output or imported text steering tools (prompt injection) | Tools are read-only, take no scope arguments, role allowlist, strict argument schemas, step and token budget; verifier checks every claim against evidence; feasibility always comes from the solver | `tests/test_ask.py::test_model_cannot_call_forbidden_tools*`, `test_verifier_challenges*` (mocked model) | Not tested with a live model; boundary filter is pattern based |
| Proprietary data | Sent to a model without consent | Offline by default; model calls need a configured provider AND workspace consent; no call in offline mode | `test_no_model_call_without_configuration_consent_or_in_offline_mode`, `test_offline_path_makes_no_network_request_at_all` | Consent is workspace wide |
| Secrets | Keys in logs, responses or git | Keys read from environment only; never returned; log filter; `.env` ignored; push script refuses staged `.env` | `test_provider_status_never_exposes_the_key`, `test_logs_redact_secrets`, `docs/verification/12_push_script.log` | Filter is pattern based |
| Spend | Runaway model cost | Timeout, 2 retries, cooldown after repeated failures, step and token ceilings, cost ceiling when prices are known | `test_provider_failure*`, `test_token_ceiling*` | Cost ceiling untested (prices unknown) |
| Equipment | Software actuating a machine | No such endpoint or tool exists; exports are labelled PROPOSED | `test_no_endpoint_can_actuate_equipment` | A human could misuse an export |
| Theme import | CSS injection through a theme file | Only a fixed set of validated choices is stored; tokens are derived in code; boot script filters cached values | `tests/test_workflow.py::test_theme_preferences*`, client `tokens.test.ts` | |

## Not addressed
Transport security (run behind TLS), CSRF is not applicable to bearer-header auth but a cookie-based deployment would need it, denial of service, audit-log tamper resistance, backup and restore, dependency scanning.

## Retention
Demo workspaces and their users are deleted 24 hours after creation, at the next server start. Other data stays until removed. Original uploads are kept so imports can be reprocessed. Model request bodies are not stored; only token counts, latency and a one-sentence stated rationale are.
