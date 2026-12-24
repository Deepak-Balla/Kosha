@echo off
rem Double-click to start Kosha with Docker.
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running. Open it, wait until it says "Engine running", then try again.
  pause
  exit /b 1
)
if not exist .env py setup_env.py
docker compose up -d --build --wait
if errorlevel 1 (
  echo Something went wrong. To see why, run: docker compose logs web
  pause
  exit /b 1
)
start http://localhost:8000
echo Kosha is running at http://localhost:8000
echo To stop it later, double-click stop.bat
pause
