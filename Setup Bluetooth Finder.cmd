@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements-finder.txt
if errorlevel 1 goto failed
echo Setup complete. Open Start Simple iPhone Finder.cmd or Start Wi-Fi Diagnostics.cmd.
pause
exit /b 0
:failed
echo Setup failed. Check the error above.
pause
exit /b 1
