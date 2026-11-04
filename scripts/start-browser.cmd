@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv. Run scripts\install-deps.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "backend\run.py" --browser
pause
