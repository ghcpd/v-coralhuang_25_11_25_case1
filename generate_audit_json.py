import json
import os

RAW = 'raw_results.json'
OUT = 'output.json'

issues = [
    {
        'id': 1,
        'title': 'after_commit missing checks',
        'root_cause': 'after_commit accessed session._changes unguarded; no existence or type checking',
        'status': 'fixed'
    },
    {
        'id': 2,
        'title': 'residual _changes between transactions',
        'root_cause': 'no cleanup or reinitialization across commits',
        'status': 'fixed'
    },
    {
        'id': 3,
        'title': 'shared mutable state on global session',
        'root_cause': 'attaching _changes to a global db.session leads to cross-session/thread leakage',
        'status': 'fixed'
    },
    {
        'id': 4,
        'title': 'non-atomic index updates',
        'root_cause': 'index updates could interleave between concurrent commits',
        'status': 'fixed'
    },
    {
        'id': 5,
        'title': 'incomplete tests',
        'root_cause': 'tests did not cover missing/leftover state or rollbacks',
        'status': 'fixed'
    },
    {
        'id': 6,
        'title': 'incorrect event binding',
        'root_cause': 'events were bound to a global session instance instead of Session-level listeners',
        'status': 'fixed'
    }
]

modifications = [
    {
        'file': 'models.py',
        'summary': 'Reimplemented SearchableMixin to use session.info for per-transaction state, added Session-level event listeners, defensive checks, atomic index updates and cleanup on rollback.'
    },
    {
        'file': 'test_concurrency.py',
        'summary': 'Added tests covering concurrent commits, missing/leftover states, rollback cleanup, wrong-type handling and transaction isolation.'
    },
    {
        'file': 'requirements.txt',
        'summary': 'Provisioned runtime and test dependencies.'
    },
    {
        'file': 'run_test.ps1 / run_test.sh',
        'summary': 'Added reproducible test runner scripts producing raw_results.json and a summarized output.json.'
    }
]

raw = {}
if os.path.exists(RAW):
    raw = json.load(open(RAW))

summary = raw.get('summary', {}) if raw else {}

report = {
    'detected_issues': issues,
    'code_modifications': modifications,
    'test_results': {
        'pytest_summary': summary,
        'raw_report': raw
    }
}

open(OUT, 'w').write(json.dumps(report, indent=2))
print(f'Wrote {OUT}')
