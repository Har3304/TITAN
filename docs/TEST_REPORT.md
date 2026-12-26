# Test report

Final run 22 December 2026, Linux. Raw logs: `docs/verification/` (`SUMMARY.tsv` lists every command and exit code). Narrative and limits: `COMPLETION_REPORT.md` section 4.

| Suite | Collected | Passed | Failed | Skipped | xfailed | Errors | Log |
|---|---|---|---|---|---|---|---|
| API and domain (`pytest --ignore=tests/test_browser.py`) | 68 | 68 | 0 | 0 | 0 | 0 | `06_pytest_api.log` |
| Browser, 390 / 768 / 1440 px (`pytest tests/test_browser.py`) | 18 | 18 | 0 | 0 | 0 | 0 | `07_pytest_browser.log` |
| Client unit: token contrast, theme validation (`npm test`) | 48 | 48 | 0 | 0 | 0 | 0 | `04_frontend_unit.log` |
| Critical failure paths, repeated | 20 | 20 | 0 | 0 | 0 | 0 | `08_pytest_critical_repeat.log` |

One earlier final run of the API suite failed (1 of 68): `06_pytest_api_FAILED_run1.log`, explained in `docs/verification/DEFECTS_FOUND_DURING_BUILD.md` item 13.

What the tests do not cover: any live model provider, Windows, Docker, PostgreSQL, concurrent users, a real process kill, screen readers, touch devices.
