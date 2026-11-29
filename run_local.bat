@echo off
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
  set "PY=.venv\Scripts\python.exe"
) else (
  set "PY=python"
)

echo Starting FastAPI backend on http://127.0.0.1:8000 ...
start "Recruitment-FastAPI" cmd /k "%PY% -m uvicorn api.main:app --host 127.0.0.1 --port 8000"

timeout /t 3 /nobreak >nul

cd frontend
if not exist "node_modules" (
  echo Installing frontend dependencies...
  call npm install
)
echo Starting local Next.js UI on http://127.0.0.1:3000 ...
call npm run dev
