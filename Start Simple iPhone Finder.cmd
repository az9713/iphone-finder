@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" app.py --simple --open
) else (
  python app.py --simple --open
)
if errorlevel 1 pause
