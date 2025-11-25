# Audit & Fix — SearchableMixin concurrency and safety

This repository demonstrates the original buggy `SearchableMixin` and a corrected implementation with extensive tests to verify concurrency, safety, and session-level event binding.

Highlights
- The original implementation attached `_changes` directly to the global `db.session`, which is unsafe across threads and sessions.
- It didn't defensively check for the presence or type of `_changes`, nor did it clear it on rollback or between transactions.
- Index updates were not atomic and could race under concurrent commits.

What I changed
- Replaced attachment of `_changes` to `db.session` with session-local storage using `session.info['search_changes']`.
- Used SQLAlchemy `event.listens_for(Session, ...)` to bind `before_commit`, `after_commit` and `after_rollback` at the Session level.
- Implemented thread-safe and atomic index updates using a global lock around the mock index.
- Added defensive type/existence checks and ensured cleanup after commit/rollback.

Files created
- `models.py` — fixed implementation and `Post` model
- `conftest.py` — pytest fixtures for Flask app and DB setup
- `test_concurrency.py` — expanded tests for concurrency, missing state, rollback, type-safety, and isolation
- `requirements.txt` — pinned dependencies
- `run_test.sh` & `run_test.ps1` — helper scripts to run tests and generate `raw_results.json` and `output.json`

How to reproduce
1. Set up a Python 3 environment (3.8+ recommended)
2. Run the shell script (UNIX-like):

```bash
./run_test.sh
```

On Windows PowerShell run:

```powershell
.\run_test.ps1
```

The scripts will create a venv, install requirements, run pytest and produce `raw_results.json` (full pytest JSON) and `output.json` (compact summary). These are saved in the repository root.
