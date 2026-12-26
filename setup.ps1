# One-time setup on Windows 11 (PowerShell). No keys, no paid services.
# NOT executed in the authoring environment: see COMPLETION_REPORT.md.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -c "import sys; assert sys.version_info >= (3, 11), 'Python 3.11 or newer is required'"
if (-not (Test-Path .venv)) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -q --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -q -r requirements.lock
& .\.venv\Scripts\python.exe -m pip install -q --no-deps -e .
if (Get-Command npm -ErrorAction SilentlyContinue) {
  Push-Location frontend; npm ci --no-audit --no-fund; npm run build; Pop-Location
} else { Write-Warning "npm not found: the API will run, but the web client needs Node 20+ to build." }
Write-Host "Setup done. Start the demo with .\run_demo.ps1"
