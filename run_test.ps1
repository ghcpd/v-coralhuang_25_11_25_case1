param()
Set-StrictMode -Version Latest
$Root = Split-Path -Parent $MyInvocation.MyCommand.Definition
$Venv = Join-Path $Root ".venv"
python -m venv $Venv
. "$Venv\Scripts\Activate.ps1"
python -m pip install --upgrade pip
pip install -r "$Root\requirements.txt"
pytest -q --json-report --json-report-file=raw_results.json
python summarize_results.py
Write-Host "Wrote output.json via summarize_results.py"
