@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Missing .venv.
  pause
  exit /b 1
)
pushd frontend
call npm run build
if errorlevel 1 (popd & pause & exit /b 1)
popd
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean "scripts\LCY样本识别器.spec" --distpath . --workpath .build\work
pause
