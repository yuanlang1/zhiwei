$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.env')) {
        Copy-Item -LiteralPath '.env.example' -Destination '.env'
    }
    uv run --env-file .env python -m app.manage migrate
    if ($LASTEXITCODE -ne 0) { throw "Database migration failed" }
    uv run --env-file .env uvicorn app.main:app --host 127.0.0.1 --port 2024 @args
    if ($LASTEXITCODE -ne 0) { throw "Backend exited with code $LASTEXITCODE" }
}
finally {
    Pop-Location
}
