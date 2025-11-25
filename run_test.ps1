Write-Output "Setting up virtual environment and running tests"
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements.txt

try {
    pytest --json-report --json-report-file=raw_results.json -q
} catch {
    # pytest may return non-zero, but json report will still be produced
}

$raw = Get-Content raw_results.json -Raw | ConvertFrom-Json
$summary = [ordered]@{
    summary = [ordered]@{
        total = $raw.summary.total
        passed = $raw.summary.passed
        failed = $raw.summary.failed
        skipped = $raw.summary.skipped
        duration = $raw.summary.duration
    }
    tests = $raw.tests
}

$summary | ConvertTo-Json -Depth 99 | Out-File -Encoding utf8 output.json
Write-Output "Wrote output.json"
