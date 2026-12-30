#!/usr/bin/env bash
# Start the current local app without granting any permissions or starting a session.
set -euo pipefail
cd "$(dirname "$0")/../.."
python=${PYTHON:-.venv/bin/python}
make build PYTHON="$python"
export FLOWDIVE_PYTHON="$("$python" -c 'import sys; print(sys.executable)')"
exec macos/.build/FlowDive.app/Contents/MacOS/FlowDive
