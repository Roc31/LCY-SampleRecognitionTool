@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\pythonw.exe" (
  echo Missing .venv. Run scripts\install-deps.cmd first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "backend\run.py"
