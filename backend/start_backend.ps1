# Start the API using the repository-local virtual environment.
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"

if (-not (Test-Path (Join-Path $PSScriptRoot "api\main.py"))) {
    throw "Backend entry point not found under $PSScriptRoot."
}

if (-not (Test-Path $python)) {
    throw "Backend environment not found. From the repository root run: python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt"
}

Write-Host "Starting ArcheoScope API at http://127.0.0.1:8003" -ForegroundColor Cyan
Write-Host "API documentation: http://127.0.0.1:8003/docs" -ForegroundColor Cyan
$previousPythonUtf8 = $env:PYTHONUTF8
$previousPythonIoEncoding = $env:PYTHONIOENCODING
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
Push-Location $repoRoot
try {
    & $python -m uvicorn api.main:app --app-dir backend --host 127.0.0.1 --port 8003 --reload
    if ($LASTEXITCODE -ne 0) {
        throw "Uvicorn exited with code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
    $env:PYTHONUTF8 = $previousPythonUtf8
    $env:PYTHONIOENCODING = $previousPythonIoEncoding
}
