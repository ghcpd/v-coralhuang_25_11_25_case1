#!/usr/bin/env bash
set -euo pipefail

# Create venv and install deps
python -m venv .venv
source .venv/bin/activate
python -m pip install -U pip
pip install -r requirements.txt

# Run tests and capture JSON report
pytest --json-report --json-report-file=raw_results.json -q || true

# Summarize raw_results.json into a compact output.json
python - << 'PY'
import json, sys
try:
    raw = json.load(open('raw_results.json'))
except FileNotFoundError:
    print('raw_results.json not found')
    sys.exit(2)

summary = {
    'summary': {
        'total': raw.get('summary', {}).get('total', 0),
        'passed': raw.get('summary', {}).get('passed', 0),
        'failed': raw.get('summary', {}).get('failed', 0),
        'skipped': raw.get('summary', {}).get('skipped', 0),
        'duration': raw.get('summary', {}).get('duration', 0.0)
    },
    'tests': raw.get('tests', [])
}

json.dump(summary, open('output.json', 'w'), indent=2)
print('Wrote output.json')
PY

echo "Raw results written to raw_results.json and summarized to output.json"
