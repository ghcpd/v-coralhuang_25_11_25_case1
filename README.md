# Flask SearchableMixin Reliability Fixes

## Overview
A corrected `SearchableMixin` for a Flask + SQLAlchemy app that updates a mock search index safely. The fixes address concurrency, session isolation, event binding, and residual `_changes` issues.

## Original Defects
- **No defensive checks**: `after_commit` assumed `_changes` exists and is a dict.
- **Stale `_changes`**: Not cleared between transactions, causing residual updates.
- **Shared mutable state**: `_changes` stored on global `db.session` (not thread/session safe).
- **Non-atomic indexing**: Index updates were unprotected, allowing race conditions.
- **Incomplete tests**: No coverage for missing/leftover `_changes` or rollbacks.
- **Improper event binding**: Used `db.session` instead of `event.listens_for(Session, ...)`.

## Fixes
- **Session-scoped tracking** via `session.info[_searchable_changes]`.
- **Defensive guards** around `_changes` existence/type.
- **Lifecycle hooks** registered on `sqlalchemy.orm.Session` (`after_begin`, `before_commit`, `after_commit`, `after_rollback`).
- **Atomic mock index** with `threading.RLock` and operation log (`search.py`).
- **SQLite concurrency-ready** engine options (StaticPool, `check_same_thread=False`).
- **Comprehensive tests** for concurrency, missing/leftover `_changes`, rollbacks, and session isolation.
- **SearchableSession** custom `Session` subclass performs snapshot-based indexing and suppresses double-processing when SQLAlchemy events are active.

## Project Structure
- `models.py` – `SearchableMixin`, SQLAlchemy setup, `Post` model, event hooks.
- `search.py` – thread-safe mock search index.
- `test_concurrency.py` – pytest suite covering concurrency and edge cases.
- `requirements.txt` – pinned dependencies.
- `run_test.sh` / `run_test.ps1` – one-click test runner producing `raw_results.json` and `output.json`.
- `output.json` – generated audit summary after running tests.

## Running Tests
### Bash (Linux/macOS/Git Bash)
```bash
./run_test.sh
```

### PowerShell (Windows)
```powershell
powershell -ExecutionPolicy Bypass -File .\run_test.ps1
```

Both scripts:
1. Create `.venv` virtual environment.
2. Install dependencies from `requirements.txt`.
3. Run `pytest` with JSON report to `raw_results.json`.
4. Generate `output.json` summary.

## Notes
- Uses SQLite in-memory database with `StaticPool` for thread-safe concurrency in tests.
- `SQLALCHEMY_EXPIRE_ON_COMMIT=False` to keep objects accessible during indexing.
- The mock index (`search.INDEX`) records an operation log for validation.
- For standalone SQLAlchemy sessions, pass `class_=SearchableSession` and `db=db` to `sessionmaker` to ensure the commit hook runs.
