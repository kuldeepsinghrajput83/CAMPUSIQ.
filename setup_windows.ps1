# CAMPUSIQ IIST Edition — One-Step Windows Setup Script
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=== 1/4 Setting up Django Backend (.venv) ===" -ForegroundColor Cyan
Set-Location "$Root\backend"
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\pip.exe" install -r requirements.txt

Write-Host "`n=== 2/4 Running Database Migrations ===" -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" manage.py migrate

Write-Host "`n=== 3/4 Seeding All 1,976 IIST Students (2024-2028 & 2025-2029) + Faculty & Admin ===" -ForegroundColor Cyan
& ".\.venv\Scripts\python.exe" manage.py seed_iist

Write-Host "`n=== 4/4 Installing React Frontend Packages ===" -ForegroundColor Cyan
Set-Location "$Root\frontend"
npm install

Set-Location $Root
Write-Host "`nSETUP COMPLETE!" -ForegroundColor Green
Write-Host "Now run: powershell -ExecutionPolicy Bypass -File .\start_windows.ps1" -ForegroundColor Yellow
