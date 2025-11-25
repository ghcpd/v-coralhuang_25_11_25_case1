#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$ROOT_DIR/.venv"
PYTHON_BIN=${PYTHON:-python3}

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN=python
fi

# Create virtual environment
if [ ! -d "$VENV_DIR" ]; then
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"

pip install --upgrade pip >/dev/null
pip install -r "$ROOT_DIR/requirements.txt"

# Run tests with JSON report
pytest -q --json-report --json-report-file="$ROOT_DIR/raw_results.json"

# Build summarized output.json
"$PYTHON_BIN" - <<'PY'
import json, pathlib, time
root = pathlib.Path(__file__).parent
raw_path = root / 'raw_results.json'
out_path = root / 'output.json'

if raw_path.exists():
    raw = json.loads(raw_path.read_text())
else:
    raw = {}

summary = {
    "timestamp": time.time(),
    "issues_detected": [
        "after_commit defensive checks",
        "_changes cleared between transactions",
        "session-scoped change tracking",
        "atomic index updates via lock",
        "Session-level event binding",
        "coverage for concurrency/rollback/missing _changes"
    ],
    "code_modifications": [
        "models.py: SearchableMixin fixes, session.info storage, event bindings",
        "search.py: thread-safe mock search index",
        "test_concurrency.py: comprehensive concurrency and isolation tests",
        "requirements.txt: dependencies including pytest-json-report",
        "run_test.sh: reproducible test runner"
    ],
    "test_results": {
        "summary": raw.get("summary"),
        "exitcode": raw.get("exitcode"),
        "created": raw.get("created"),
    }
}

out_path.write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
PY
