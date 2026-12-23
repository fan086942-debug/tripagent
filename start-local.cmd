@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo See README.md for setup.
  pause
  exit /b 1
)
if not exist "frontend\dist\index.html" (
  echo Run npm ci and npm run build inside frontend first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import json,urllib.request; assert json.load(urllib.request.urlopen('http://127.0.0.1:8787/api/health',timeout=2))['service']=='TripAgent'" >nul 2>nul
if not errorlevel 1 (
  echo TripAgent is running at http://127.0.0.1:8787/
  exit /b 0
)
echo TripAgent http://127.0.0.1:8787/
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8787 --no-access-log
if errorlevel 1 pause
