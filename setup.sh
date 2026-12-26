#!/usr/bin/env bash
# One-time setup on Linux/macOS. No keys, no paid services.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11 or newer is required"'
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.lock
pip install -q --no-deps -e .
if command -v npm >/dev/null 2>&1; then
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
else
  echo "npm not found: the API will run, but the web client needs Node 20+ to build." >&2
fi
echo "Setup done. Start the demo with ./run_demo.sh"
