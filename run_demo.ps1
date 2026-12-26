# One command: sets up on first use, then serves the app with the demo entry at http://localhost:8000
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv) -or -not (Test-Path frontend\dist\index.html)) { & .\setup.ps1 }
$port = if ($env:PORT) { $env:PORT } else { "8000" }
Write-Host "TITAN is starting on http://localhost:$port  (press Ctrl+C to stop)"
& .\.venv\Scripts\python.exe -m uvicorn titan.main:app --host 127.0.0.1 --port $port
