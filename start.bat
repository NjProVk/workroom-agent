@echo off
rem Opens Workroom Agent without a console window: pythonw.exe is Python with no console.
rem The app writes what it prints to agent-sim.log in its data folder.
rem start-console.bat starts it with the console, to watch that output live.
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" main.py %*
  exit /b 0
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw main.py %*
  exit /b 0
)
rem No pythonw: the console stays, as before.
python main.py %*
if errorlevel 1 pause
