#!/usr/bin/env bash
# One command: sets up on first use, then serves the app with the demo entry at http://localhost:8000
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] && [ -f frontend/dist/index.html ] || ./setup.sh
. .venv/bin/activate
echo "TITAN is starting on http://localhost:${PORT:-8000}  (press Ctrl+C to stop)"
exec uvicorn titan.main:app --host 127.0.0.1 --port "${PORT:-8000}"
