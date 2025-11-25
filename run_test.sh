#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
VENV_DIR="$ROOT_DIR/.venv"

python -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip
pip install -r "$ROOT_DIR/requirements.txt"

# Run pytest and generate JSON report
pytest -q --json-report --json-report-file=raw_results.json

# Create summarized output.json via Python script
python summarize_results.py

echo "Tests complete. See raw_results.json and output.json"
