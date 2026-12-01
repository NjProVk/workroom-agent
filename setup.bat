@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failure
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-engine.txt
if errorlevel 1 goto failure
rem In a git checkout: every commit is checked for private files first (scripts/check_private.py).
if exist ".git" git config core.hooksPath .githooks >nul 2>nul
echo.
echo Ready. Run start.bat (the window) or start-cli.bat (the console without it)
exit /b 0
:failure
echo Setup failed. See the error above.
pause
exit /b 1
