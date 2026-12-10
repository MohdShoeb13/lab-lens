# Launch LabLens backend (port 8000) and frontend (port 5173) in separate PowerShell windows.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path "$root\fixtures\pdfs\2024_01_apex_comprehensive.pdf")) {
    Write-Host "Generating synthetic lab PDFs..." -ForegroundColor Cyan
    & "$root\.venv\Scripts\python.exe" "$root\fixtures\generate_synthetic_pdfs.py"
}

Write-Host "Starting LabLens FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root'; & '$root\.venv\Scripts\uvicorn.exe' backend.main:app --reload --port 8000"

Write-Host "Starting LabLens Vite frontend on http://localhost:5173 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; npm run dev"
