# Flask SearchableMixin Fix

This repo implements fixes to a buggy SearchableMixin exposing concurrency and session-scope issues.

Highlights:
- Use Session.info to store per-session change sets
- Reinitialize changes on each transaction
- Defensively check for presence of changes
- Use SQLAlchemy event system at Session level
- Use a lock to make index updates atomic and ordered

Run tests with:
- On Windows PowerShell: `python -m venv .venv; .\.venv\Scripts\Activate; pip install -r requirements.txt; pytest --json-report --json-report-file=raw_results.json`

The repository provides `run_test.sh` for Unix-like environments and `requirements.txt` for installing dependencies.
