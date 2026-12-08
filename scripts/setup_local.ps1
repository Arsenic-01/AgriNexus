# Apollo AgriNexus Local Setup Script (Windows PowerShell)
$ErrorActionPreference = "Stop"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example"
}

Write-Host "Installing backend dependencies..."
.\backend\.venv\python.exe -m pip install -r .\backend\requirements.txt
.\backend\.venv\python.exe -m pip install torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu

Write-Host "Training ML & PyTorch models..."
$env:PYTHONPATH = "$PWD\backend"
.\backend\.venv\python.exe -m app.ml.train_pipeline

Write-Host "Installing frontend dependencies..."
Push-Location frontend
npm install
Pop-Location

Write-Host "Setup complete. Start backend with uvicorn and frontend with npm run dev."
