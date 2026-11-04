@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 (echo Python 3 is required. & pause & exit /b 1)
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 (pause & exit /b 1)
pushd frontend
call npm install
if errorlevel 1 (popd & pause & exit /b 1)
call npm run build
popd
pause
