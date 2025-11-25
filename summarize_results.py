import json
import os

raw = 'raw_results.json'
out_file = 'output.json'
if not os.path.exists(raw):
    print('raw_results.json not found')
    raise SystemExit(1)

r = json.load(open(raw))
summary = {
    'tests_total': r.get('summary', {}).get('total', 0),
    'passed': r.get('summary', {}).get('passed', 0),
    'failed': r.get('summary', {}).get('failed', 0) if 'failed' in r.get('summary', {}) else 0,
    'skipped': r.get('summary', {}).get('skipped', 0) if 'skipped' in r.get('summary', {}) else 0,
    'duration': r.get('duration', 0.0)
}

out = {
    'detected_issues': [
        'after_commit did not check for session._changes',
        'changes not cleared between transactions',
        'changes attached to global db.session not thread/session-safe',
        'index updates lacked atomicity',
        'not using Session-level event binding',
    ],
    'modifications': [
        'Use session.info to store per-session changes',
        'Added defensive checks and reinitialization in before_commit',
        'Added before_flush to detect new/dirty/deleted objects',
        'Added index update lock to serialize updates',
        'Used event.listens_for(Session, ...) to bind handlers',
    ],
    'raw_report': r,
    'summary': summary,
}

with open(out_file, 'w') as f:
    json.dump(out, f, indent=2)

print('Wrote', out_file)
