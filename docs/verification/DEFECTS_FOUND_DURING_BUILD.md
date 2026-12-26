# Defects found by the checks while building, and what was done

Written from the build session. Except where a log is named, the raw failing output of these earlier runs was **not** kept; the fixes and the tests that now cover them are in the repository.

| # | Found by | Defect | Fix | Covered now by |
|---|---|---|---|---|
| 1 | `tests/test_domain.py` | The anomaly detector raised a persistent alarm for a single-sample spike (the spike lingered in the smoother) | Median-of-3 before smoothing (`anomaly/2`) | `test_anomaly_baseline_is_time_split_and_ignores_missing_samples` |
| 2 | first end-to-end smoke run | The verifier wrongly challenged true statements: times inside "13:00–14:00" were not found because the evidence was JSON-escaped | Compare against unescaped evidence; simpler time pattern | `tests/test_ask.py::test_policy_tool_selection*` (expects zero challenges) |
| 3 | `tests/test_permissions.py::test_logs_redact_secrets` | Log redaction replaced "Authorization: Bearer" but left the token | Pattern rewritten | same test |
| 4 | first browser run | The log filter broke the web server's access log formatting | Filter redacts message and arguments separately | manual: `docs/verification/11_clean_install_linux.log` shows a clean start |
| 5 | first smoke run | Inserts failed on foreign keys because parents were not flushed first | Explicit flush order | whole suite |
| 6 | browser flow at 768 px (intermittent) | "Latest draft" and "latest run" were ordered by a timestamp with one-second resolution, so two records in the same second could be picked in the wrong order | Microsecond timestamps, rounded only for display | `tests/test_browser.py::test_acceptance_flow_ui_to_export[768]` |
| 7 | browser flow at 390 px | Horizontal overflow: grid columns, the "Spare arrives" label near the right edge, non-wrapping tags | CSS and label placement | `no_overflow` assertions, `test_mobile_layout_390` |
| 8 | browser state test | After a demo reset the run panel still showed a run that no longer existed | Panel follows the workspace's current run | `test_empty_denied_partial_offline_and_retry_states` |
| 9 | same test | A partial run did not say why it was partial | Monitor summary names the missing baseline | same test |
| 10 | `tests/test_acceptance.py` | Scenario input silently accepted unknown fields (for example an injected "expected" block) | Unknown fields rejected | `test_adversarial_scenario_input_is_rejected` |
| 11 | `tests/test_acceptance.py` | Zero planned time crashed demo seeding (an empty dataset) | Empty datasets skipped; errors returned as 422 | `test_boundary_zero_planned_time_is_undefined` |
| 12 | lint with Python 3.11 target | An f-string used syntax valid only from Python 3.12 | Rewritten | `ruff` |
| 13 | final verification, run 1 (**log kept: `06_pytest_api_FAILED_run1.log`**) | `test_presenter_view_is_redacted_at_the_api_boundary` failed once: the test searched for the cost "148", which can also occur inside a random hexadecimal id. A fault in the TEST, not a leak | Test now searches for "148.0" | the same test, repeated 3 times, then the full run in `06_pytest_api.log` |

Also during the build, two test assertions were wrong and were corrected rather than the code: a contrast probe that measured colours mid-transition, and a browser test that blocked its own in-process client.
