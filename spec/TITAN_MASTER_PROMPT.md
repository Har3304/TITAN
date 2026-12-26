# TITAN | Manufacturing intelligence

Act as the principal engineer, domain analyst, test lead and product designer for TITAN. Build a working, independently runnable Git repository in the assigned workspace. Implement the software, run it and provide evidence. A plan alone is insufficient. If you have chat access only, deliver a runnable file tree and complete files in dependency order, clearly marking anything unexecuted.

## 1. Product commitment

Plant planners need to schedule inspections without hiding the production impact of downtime.

Build a maintenance window planner that aligns anomaly evidence with production commitments, technician availability and spare stock. Show how a delayed spare changes the feasible schedule.

Use this as the primary sales demonstration. Design the first session around one decision, its evidence, an editable assumption and an export the buyer can take into a meeting. Show why a human would return on a second day. Provide both a fresh workspace and an isolated demo workspace. Never seed customer accounts with sample records.

## 2. Competitive starting point

Public vendor material reviewed 19 December 2026. These are product descriptions, not independent performance evaluations.

- [IBM Maximo Predict — predictive models using maintenance context](https://www.ibm.com/docs/en/ma-pmis?topic=product-overview)
- [Augury — machine health monitoring](https://www.augury.com/lp/the-solution/)

Use these as functional reference points. Verify relevant claims with official documentation when web access is available. Record date, URL, observed capability, release or preview limits, how our workflow differs and a reproducible comparison test in docs/competition.md. Check whether comparable functionality already exists before writing positioning. If it does, focus on a measurable workflow advantage. If access fails mark the claim unverified. Never infer absence from silence, copy proprietary layouts or invent superiority, testimonials, usage statistics or ROI. Limit initial research to this workflow, then implement.

## 3. Build the domain engine

Ingest synthetic sensor streams, equipment hierarchy, work orders, shifts, quality counts and parts inventory. Align time windows and units, detect missing sensors, compute OEE factors, train a time-split anomaly baseline and use a constraint solver for proposed inspection windows.

Create a versioned relational model and migrations. Specify keys, units, required fields, validity intervals and the source of each derived value. Implement ingestion preview, corrections, duplicate handling, rejected-row reasons, provenance and reversible reprocessing. Store originals separately from transformations. Maintain a typed boundary between observed facts, calculated results, model suggestions and human decisions. Calculate quantities in code. Round only at presentation unless domain rules specify otherwise.

## 4. Agent behavior and operational boundaries

A monitor separates missing telemetry from anomalies. A diagnostic assistant cites sensor windows and recent work. A planner checks resources and deadlines. A quality reviewer verifies OEE and sends a draft inspection request to a qualified operator.

Implement these as logical roles with typed inputs, tool permissions, output schemas, explicit stop conditions and a shared run identifier. Use deterministic functions for checks and arithmetic. Use model calls for genuine ambiguity, planning or explanation. Prefer one call over a swarm when it produces an equally verified outcome. Include a sample trace showing the decision, tool, sanitized parameters, result, evidence references, duration and cost. Never expose hidden reasoning.

Decision support only. Never control equipment, override safeguards or provide hazardous repair instructions. Avoid unsupported remaining-life estimates.

Provide three modes. Offline uses actual rules and algorithms with no external requests. Assisted proposes actions and previews the diff. Bounded automation performs only allowlisted, reversible internal steps under workspace policy. Surface unavailable functions honestly. Switching mode preserves validated work and rechecks pending actions. Bind approval to input hash, action, reviewer and expiry. Invalidate it when data changes.

## 5. Client-facing UI

Use a production-line schematic over synchronized sensor strips. Select a machine to reveal cycle losses and drag a proposed inspection across the shift calendar. Show conflicts inline and provide an accessible schedule table.

Use Blueprint initially. Give this product its own information architecture. Open on its main task. Provide a concise public demo entry, workspace switcher, import or connect, saved runs, evidence, review history, settings and role-appropriate exports. Add a context-aware Ask panel with suggested questions based on the selected record. Answers must link to permitted evidence and offer a preview before any change. Include a presenter view that hides sensitive details at the API boundary.

Build a live appearance studio with six selectable presets. The swatches below are canvas, surface, primary text and accent, respectively.

- Neural Nexus — #0B1120 / #151F35 / #EEF4FF / #81E6D9. ink navy, precise luminous paths, restrained geometric sans, 10px corners.
- Porcelain — #F4F5F8 / #FFFFFF / #19273A / #2949B5. white planes, cobalt rules, airy spacing and editorial headings.
- Blueprint — #062B46 / #103B59 / #F2FAFF / #80DEFF. technical grid only on canvases, square corners and tabular labels.
- Copper Atelier — #F8F0E5 / #FFFBF5 / #36241B / #993D18. warm paper, serif report titles, copper annotations and fine rules.
- Orchid — #211633 / #32244A / #FCF6FF / #E4B6FF. plum surfaces, soft violet focus halos and rounded inspectors.
- Field Notes — #EAF2EB / #FAFFFA / #16392E / #086149. sage canvas, forest ink, compact field labels and subtle contour lines.

Derive both light and dark variants of every preset through semantic tokens. Support system mode, high contrast, compact/comfortable/spacious density, reduced/off/full motion, adjustable type size and a validated custom accent. Include chart palettes, patterns, tooltips, tables, dialogs, code blocks and exports. Persist personal choices over workspace defaults. Offer temporary preview, undo, reset and versioned JSON import/export with strict token validation. Avoid a flash of the wrong theme on reload.

Make the key interaction visible within the first viewport. Use progressive detail, clear hierarchy and legible numbers. Animate real state changes with short transitions and live events. No decorative loading delays, fictional agent activity or page refresh flicker. Preserve selection, filters, scroll, unsaved edits and running tasks when switching themes. Support keyboard use, visible focus, non-color status cues, chart data tables, 4.5:1 normal text contrast and touch targets. Verify at 390, 768 and 1440 px. Provide useful empty, loading, partial, stale, denied, offline and retry states.

## 6. Acceptance scenario and evaluation

For 480 planned minutes, 420 running minutes, a one-minute ideal cycle, 400 total and 380 good units, calculate OEE of 79.17%. Inject a sensor outage and a later anomaly. Delay the required part and remove the infeasible inspection slot. Export a proposed work order.

Create this fixture first with expected outputs in an independent test file. Provide a one-click reset, step-through mode, an editable alternative input and a downloadable result. The demo must invoke the same service code as real inputs. Do not hardcode outcomes. Include at least two boundary cases, one adversarial input, one missing dependency and a changed-input regression. Prove that an unauthorized user cannot retrieve a result by guessing an ID.

Measure false alarms per shift, lead time on labeled synthetic faults, schedule feasibility and lost planned output versus fixed thresholds.

Publish numerator, denominator, units, sample size, seed, configuration and raw results. Compare baseline and proposed method on identical held-out examples. Separate synthetic results, replayed responses and live calls. Report regressions and inconclusive results. Include a short buyer pilot plan with a measurable success threshold agreed before evaluation. Never present a target as an observed result.

## 7. Engineering constraints

- Inspect the repository and its instructions first. Preserve unrelated work, record baseline tests and reuse suitable existing services. For greenfield use Python, FastAPI, Pydantic, SQLAlchemy migrations, SQLite locally, optional PostgreSQL, React with TypeScript and accessible reusable components. Choose libraries suited to this domain. Avoid compulsory paid services and GPU dependencies. Target Windows 11 and Linux with 32 GB system RAM and a 4 GB GPU. Use small CPU-friendly fixtures.
- Support a configurable Hugging Face inference adapter first, optional Groq or Ollama and a genuinely disconnected path. Keep model IDs, capabilities, limits and pricing configurable. Store keys server-side. Set timeout, bounded retries, cooldown, cancellation, token and cost ceilings. Treat unknown prices as unknown. Use recorded fixtures only in clearly marked tests or replay mode.
- Provide typed API contracts for intake, validation, execution, progress, cancellation, review, replay and export. Return a durable run ID for long work. Stream events with reconnect and sequence deduplication. Checkpoint completed steps. Use idempotency keys, transactions and explicit handling of interrupted writes. Enforce tenant and role permissions at every endpoint, job, cache, file and export. Treat model outputs, imported content and web pages as untrusted. Limit file size and parser resources, sanitize rendering and spreadsheet exports, redact logs and document retention.
- Make the repository self-contained. If an OMNI runtime is available, integrate behind an adapter only where useful. No private IAEA, Lumiere or other portfolio checkout may be required. No publishing, external messages, paid provisioning or live operational changes as part of the demo.

## 8. Delivery order and proof

1. Write a short scope, architecture diagram, data contracts and acceptance tests. Implement the seeded workflow from import through export before expanding the feature set.
2. Add the project-specific differentiator, real input path, review workflow, persistence and recovery. Run the fixture after each milestone. Then complete the theme studio and responsive views.
3. Test unit logic, integrations, permissions, provider failure, replay and browser flows. Automate token contrast across all variants, switch every preset during a run and inspect screenshots for overlap. Test reduced motion and keyboard operation. Verify a clean install with no credentials. Record which commands actually succeeded.
4. Deliver source, lockfiles, .env.example without secrets, Docker Compose, native setup for PowerShell and Bash, CI for the repository host, synthetic data generator, API docs, threat model, test and benchmark reports, screenshots and a 90-second sales demo script. In the README lead with the buyer decision, a real screenshot, a one-command demo, measured outcome and limitations.
5. Maintain STATUS.md with completed work, open risks and exact resume command. Keep implementing without approval pauses for ordinary local work. If the context limit approaches, save a checkpoint and a precise continuation prompt. Finish with a requirement-to-file-and-test matrix. Distinguish implemented, tested, mocked, unverified and deferred. Never claim a live integration passed on fixture evidence.

## 9. Mandatory design-reference integration

Inspect the three supplied conceptual images at original resolution. Use their component hierarchy, interactions, colors and information structure as inspiration. They are visual mockups, not screenshots of a working application. Navigation names, figures and logo treatment may differ: establish a single coherent original brand and shared component system.

- `Reference_Images/01_Production_line.png`: Use a production-line schematic over synchronized sensor strips. Select a machine to reveal cycle losses and drag a proposed inspection across the shift calendar. Show conflicts inline and provide an accessible schedule table.
- `Reference_Images/02_Inspection_planner.png`: Which slot remains feasible after the delay? Check OEE against good units times ideal cycle divided by planned time. Treat zero planned time as undefined. Keep missing telemetry separate from anomalies. Remove infeasible windows and export only a proposed order. Never actuate equipment.
- `Reference_Images/03_Work_order.png`: Show the draft with evidence links, approval state, role-specific redaction and a theme drawer. Test all six presets while a review is open.

The master prompt's functional requirements and independently computed acceptance tests take precedence over the images' illustrative details. Use actual stored records, test results and system events to generate all metrics, statuses, dates, timelines and activity animations. No fake agent animations or hardcoded dashboard values. Apply the six switchable themes and accessibility features in section 5 across all application pages, preserving filters, inputs, running work and selected records. Never render a static reference PNG as a functional screen. Implement accessible, responsive UI components; document intentional design deviations and implementation gaps in the honest completion report.
## 10. Mandatory honest completion report and verification

Treat the completion report as a deliverable and an evidence-based assessment, not a persuasive sales document. Freeze a requirements register (docs/REQUIREMENTS_MATRIX.md or a machine-readable equivalent) before implementation: assign stable IDs to every substantive requirement in sections 1–9, including the design reference instructions, the domain-specific acceptance checks below, and all required deliverables. Break compound items into meaningful, testable obligations. Record any refinements with a reason and keep rejected/deferred items in the denominator. Do not pad the denominator with trivial tasks or drop difficult requirements to improve a score.

### Evidence and classifications

For every requirement record:
- stable ID, exact requirement or source section, scope, priority (critical / core / enhancement), expected observable behavior and acceptance criteria;
- implementation status (implemented / partial / missing), evidence paths and relevant symbols or endpoints, and the reproducible test command or manual verification steps;
- verification status (pass / fail / not run / blocked), environment (offline, synthetic fixture, mocked provider, actual local integration, or live external service), expected vs actual observation, and a log, screenshot, test ID, trace or artifact path;
- remaining limitations, cause or blocker, and next action. A failed verification remains failed even if code was written. A mock does not prove a live integration. An unsupported claim is unverified. Features without tests or witnessed verification are not verified.

Use the actual repository and exact commands, never generated or guessed evidence. Keep raw outputs in docs/verification/ (redact secrets, credentials and personal data). Record the command, timestamp, working directory, exit code, environment versions, and current commit hash or working tree status for the final run. If an execution environment is unavailable, label the affected verification blocked or not run. Do not claim a successful build or browser run based on visual reference PNGs. A static UI showing fabricated data does not pass. Never conceal failing, skipped, xfailed, flaky, or disabled tests.

### Required acceptance checks

- **TITAN-01 · critical.** For 480 planned minutes, 420 running minutes, a one-minute ideal cycle, 400 total and 380 good units, calculate OEE of 79.17%. Inject a sensor outage and a later anomaly. Delay the required part and remove the infeasible inspection slot. Export a proposed work order. Use ACCEPTANCE_CASE.json and independently derive the results. Never load expected values into the service.
- **TITAN-02 · changed evidence.** Check OEE against good units times ideal cycle divided by planned time. Treat zero planned time as undefined. Keep missing telemetry separate from anomalies. Remove infeasible windows and export only a proposed order. Never actuate equipment.
- **TITAN-03 · assisted mode.** Ask “Which slot remains feasible after the delay?” and repeat after the changed input. Show which evidence the model requested, how its tool selection changed and where the verifier challenged unsupported conclusions. Keep model decisions separate from human review.
- **TITAN-04 · delivery.** Run the case through UI, API and export. Check stale approvals, workspace isolation, theme persistence and reset. Enforce this boundary throughout the workflow. Decision support only. Never control equipment, override safeguards or provide hazardous repair instructions. Avoid unsupported remaining-life estimates.

### Two separate demonstrations

Preserve a real offline calculation path. In assisted mode require an adaptive, bounded investigation where intermediate evidence changes which tool the model selects next. Show two contrasting runs with sanitized tool arguments, outputs, failure handling and verification. Label fixed workflows, replayed responses and model actions separately. One explanatory API call proves connectivity only. If live inference is unavailable, keep the offline demo runnable and mark assisted mode unverified. Never send proprietary data to a model without authorisation. Keep the supplied test expectations outside the application's runtime.

Common gates:
- Run the full available automated suite and report passed, failed, skipped, xfailed, errors and collected counts separately. Record baseline (if available), changes and final outcomes; if no baseline exists say so. Repeat critical failure-path tests. Keep test logs and investigate regressions without weakening assertions.
- Verify clean install and startup without paid services or API keys in the environment(s) actually available. Run lint/type/build checks, API integration and permission tests, negative cases, file/input limits, recovery, exports and offline mode. Report what happened on Windows and Linux separately; untested platforms remain unverified.
- Run browser-based tests at 390, 768, 1440 px and save actual implementation screenshots. Validate all six presets, each light/dark variant, keyboard navigation, contrast, state persistence, selected chart/graph data agreement, reduced motion, responsiveness, error/empty/offline states. Describe material departures from design references and why. Aesthetic assessment is subjective; list observable deviations and include screenshots for review.
- If genuine provider credentials have been supplied safely and a run is permitted, execute a bounded live provider test and show the provider, actual model, request/response metadata, outcome, usage and measured/estimated cost. Otherwise explicitly report live LLM behavior as untested, apart from clearly marked mocks and replay. Never expose a secret or incur unapproved spending. Differentiate measured numbers from estimates and synthetic fixtures.
- In docs/competition.md separate public vendor evidence, observed features, proposed differentiators and benchmark results. Compare only under comparable conditions. If there is no hands-on competitor test, say so. Report duplicate/overlapping competitor features honestly, and give no unsupported superiority or client demand claims.
- Where possible, run a fresh verification pass as a separate reviewer or in a fresh context, using only the requirements, actual files and artifacts. If not possible, record that the report is self-audited and identify what independent verification remains. Never invent an independent reviewer.

### Report contents

Save COMPLETION_REPORT.md in the repository root and a requirement-to-evidence matrix in docs/. Keep STATUS.md up to date across checkpoints. Include:

1. **Executive verdict:** status as prototype, demo-ready, pilot-candidate, or incomplete; what actually works end-to-end, supported modes, and the top three unresolved risks. This is a readiness judgment, not certification of production security or reliability.
2. **Scope and completion:** total registered requirements N; implemented count I (only fully implemented); verified count V (fully implemented plus passed applicable acceptance checks); partial, missing, failed, blocked and not-run counts. Report implementation coverage I/N and verified coverage V/N as separately labeled percentages, with explicit counts and unrounded calculations. A requirement needing live validation is not fully verified by a mock. Scope-dependent optional live integrations may be marked not applicable only when explicitly justified and separately enumerated; never silently remove obligations. For critical/core/enhancement levels give the same counts. Do not interpret these fractions as percentages of code quality or accuracy.
3. **Functional inventory and real evidence:** feature-by-feature matrix and links to actual code, tests and artifacts. Clearly identify any placeholder, stub, hardcoded fixture, disabled route, TODO, partially integrated screen, or missing reference behavior.
4. **Test and build evidence:** baseline and final command table (command, environment, result, exit code, log path, counts); exact reproduction steps and observed examples, including negative cases and failures.
5. **AI/provider report:** available/configured/live-verified/mocked/not-tested providers, real agent roles, deterministic functions, actual measured requests/tokens/latency, fallback/recovery, security redaction, budget behavior. Distinguish true AI capabilities from deterministic execution and scripted simulations.
6. **Differentiator evaluation:** fixture inputs, independent expected outputs, observed outputs, comparison baseline, sample size, metric definitions, failures, and whether the results support the proposed client benefit. No invented ROI.
7. **UI and UX audit:** screen-by-screen design mapping, six-theme matrix, actual screenshots across widths/modes, navigation functionality, animation provenance, accessibility and known visual defects. Note all deviations from the supplied design images.
8. **Operational/security readiness:** permissions/tenant isolation, data persistence, schema and migrations, idempotency/replay, secret handling, logging and threat-model limitations. Evaluate deployment and installation separately from unit tests.
9. **Known gaps and concrete remediation:** ordered by critical, major and minor; include exact affected files/tests, cause, suggested fix and verifiable acceptance check. State any remaining capability that cannot be assessed with available credentials, resources or evidence. Give a realistic effort range only if grounded, explicitly label uncertainty.
10. **Reproduction and handover:** exact setup/run/test/demo/reset/export commands, requirements matrix location, verification logs, and a concise continuation prompt for the first unverified critical item.

Readiness rule: do not declare demo-ready if a critical end-to-end demo or permission gate fails, is blocked, or remains unverified. A verified offline demo can be demo-ready with explicitly disclosed untested live features. Do not declare pilot-candidate if required pilot integrations or security gates are unverified. A fully passing test suite alone is insufficient. State the strongest readiness level actually supported by the evidence. Fix defects when feasible, rerun, and retain earlier failure evidence. If implementation is interrupted, produce a dated interim report using the same classifications so a fresh session can resume. The report should be candid enough for an external reviewer to reproduce or challenge every material claim.
