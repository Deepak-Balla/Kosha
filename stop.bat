@echo off
rem Stops Kosha. Your data is kept.
cd /d "%~dp0"
docker compose stop
pause
