#!/usr/bin/env bash
set -e
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pytest -q --json-report --json-report-file=raw_results.json
python - <<'PY'
import json, sys
with open('raw_results.json') as f:
    d=json.load(f)
summary={
    'total': d['summary']['total'],
    'passed': d['summary']['passed'],
    'failed': d['summary']['failed'],
    'duration': d['summary']['duration']
}
with open('output.json','w') as f:
    json.dump({'summary': summary, 'errors': d.get('errors',[])}, f, indent=2)
print('WROTE output.json')
PY
