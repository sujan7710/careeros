# CAREEROS local development bootstrap script (Windows PowerShell)
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
    Write-Host "Created .env from .env.example" -ForegroundColor Green
} else {
    Write-Host ".env already exists, skipping copy." -ForegroundColor Yellow
}

Write-Host "Creating Python virtual environment and installing backend dependencies..." -ForegroundColor Cyan
Set-Location "$Root\backend"
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
Set-Location "$Root\frontend"
npm install

Write-Host "Bootstrap complete! Start Postgres with 'docker compose up -d postgres redis', run 'alembic upgrade head' in backend/, then start uvicorn and vite." -ForegroundColor Green
Set-Location $Root

