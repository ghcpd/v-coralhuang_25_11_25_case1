$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $RootDir ".venv"
$PythonBin = if ($env:PYTHON) { $env:PYTHON } else { "python" }

if (-not (Test-Path $VenvDir)) {
    & $PythonBin -m venv $VenvDir
}

# Activate venv for this session
$env:VIRTUAL_ENV = $VenvDir
$env:Path = (Join-Path $VenvDir "Scripts") + ";" + $env:Path

pip install --upgrade pip | Out-Null
pip install -r (Join-Path $RootDir "requirements.txt")

# Run tests
pytest -q --json-report --json-report-file (Join-Path $RootDir "raw_results.json")

# Summarize to output.json
$env:PY_ROOT = $RootDir
$pyCode = @"
import json, pathlib, time, os
root = pathlib.Path(os.environ['PY_ROOT'])
raw_path = root / 'raw_results.json'
out_path = root / 'output.json'
raw = json.loads(raw_path.read_text()) if raw_path.exists() else {}
summary = {
    'timestamp': time.time(),
    'issues_detected': [
        'after_commit defensive checks',
        '_changes cleared between transactions',
        'session-scoped change tracking',
        'atomic index updates via lock',
        'Session-level event binding',
        'coverage for concurrency/rollback/missing _changes'
    ],
    'code_modifications': [
        'models.py: SearchableMixin fixes, session.info storage, event bindings',
        'search.py: thread-safe mock search index',
        'test_concurrency.py: comprehensive concurrency and isolation tests',
        'requirements.txt: dependencies including pytest-json-report',
        'run_test.sh: reproducible test runner'
    ],
    'test_results': {
        'summary': raw.get('summary'),
        'exitcode': raw.get('exitcode'),
        'created': raw.get('created'),
    }
}
out_path.write_text(json.dumps(summary, indent=2))
print(json.dumps(summary, indent=2))
"@
python -c "$pyCode"
