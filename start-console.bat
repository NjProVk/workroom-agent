@echo off
rem Workroom Agent with its console: what the app prints shows here (start.bat opens it without one).
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" main.py %*
) else (
  python main.py %*
)
if errorlevel 1 pause
