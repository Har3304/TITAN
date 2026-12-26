#!/usr/bin/env bash
# Runs every available check and keeps the raw output in docs/verification/.
# Usage: scripts/verify.sh            (from the repository root, inside the virtual environment)
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=docs/verification
mkdir -p "$OUT"
SUMMARY="$OUT/SUMMARY.tsv"
printf 'check\tcommand\texit_code\tlog\n' > "$SUMMARY"
run() { # name, command...
  local name="$1"; shift
  local log="$OUT/$name.log"
  {
    echo "# command: $*"
    echo "# started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "# cwd: $(pwd)"
    echo "# os: $(uname -srm)"
    echo "# python: $(python --version 2>&1) | node: $(node --version 2>&1) | npm: $(npm --version 2>&1)"
    echo "# git: $(git rev-parse --short HEAD 2>/dev/null || echo 'no commit: working tree only')"
    echo "# ---"
  } > "$log"
  "$@" >> "$log" 2>&1
  local code=$?
  echo "# exit_code: $code" >> "$log"
  printf '%s\t%s\t%s\t%s\n' "$name" "$*" "$code" "$log" >> "$SUMMARY"
  echo "[$code] $name"
}
run 01_ruff ruff check backend tests
run 02_mypy mypy
run 03_frontend_typecheck npm --prefix frontend run typecheck
run 04_frontend_unit npm --prefix frontend test
run 05_frontend_build npm --prefix frontend run build
run 06_pytest_api python -m pytest -q -rA --ignore=tests/test_browser.py -p no:cacheprovider -W ignore::DeprecationWarning
run 07_pytest_browser python -m pytest -q -rA tests/test_browser.py -p no:cacheprovider -W ignore::DeprecationWarning
run 08_pytest_critical_repeat python -m pytest -q -rA -p no:cacheprovider -W ignore::DeprecationWarning tests/test_acceptance.py tests/test_permissions.py tests/test_runs.py::test_crash_after_checkpoint_resumes_without_repeating_work tests/test_runs.py::test_a_failing_step_leaves_no_partial_writes tests/test_workflow.py::test_approval_is_bound_to_inputs_and_goes_stale_when_data_changes tests/test_ask.py::test_provider_failure_retries_are_bounded_then_cooldown_then_fallback_mock
run 09_benchmark python -m titan.bench --shifts 300 --seed 11
run 10_migrations_fresh_db env TITAN_DB_URL=sqlite:////tmp/titan_verify_mig.db alembic upgrade head
cat "$SUMMARY"
