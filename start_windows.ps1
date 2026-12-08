# CAMPUSIQ IIST Edition — One-Step Launcher (Backend + Frontend)
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting Django Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; .\.venv\Scripts\Activate.ps1; python manage.py runserver"

Write-Host "Starting React Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173/login"
