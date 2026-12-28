@echo off
rem A .venv with the app's and the engine's dependencies (setup.sh on macOS and Linux).
rem   setup.bat             the window, and the command workroom for the terminal
rem   setup.bat --console   the terminal alone: 600 MB instead of 1 GB, and no window
setlocal
cd /d "%~dp0"
set "CONSOLE="
if /i "%~1"=="--console" (set "CONSOLE=1") else if not "%~1"=="" (
  echo setup.bat does not know %~1. setup.bat installs everything, setup.bat --console the terminal alone. 1>&2
  exit /b 2
)
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failure
if defined CONSOLE goto console
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-engine.txt
if errorlevel 1 goto failure
set "SERVERS=network browser desktop-pilot machine-pilot"
goto servers
:console
".venv\Scripts\python.exe" -m pip install -r agent_sim\requirements.txt -r requirements-terminal.txt
if errorlevel 1 goto failure
set "SERVERS=network"
:servers
rem The MCP servers that come with the app run on packages of their own (scripts/vendor_mcp.py).
rem pip would compare them with the app's packages and say "ERROR" where nothing is wrong.
for %%s in (%SERVERS%) do (
  ".venv\Scripts\python.exe" -m pip install --upgrade --no-warn-conflicts --target mcp-servers\%%s\packages -r mcp-servers\%%s\requirements.txt
  if errorlevel 1 echo %%s's packages were not installed; the app works without it.
)
rem In a git checkout: every commit is checked for private files first (scripts/check_private.py).
if exist ".git" git config core.hooksPath .githooks >nul 2>nul
echo.
rem workroom, typed in any folder: bin goes on your own PATH. It says itself what is left to do, if anything.
".venv\Scripts\python.exe" -m sim_gui.services.terminal_command add
if errorlevel 1 echo Start it by its place: "%~dp0bin\workroom.cmd"
echo.
if defined CONSOLE (
  echo Ready. Type workroom in the folder of your project. setup.bat adds the window later.
) else (
  echo Ready. Run start.bat ^(the window^), or type workroom in the folder of your project.
)
exit /b 0
:failure
echo Setup failed. See the error above.
pause
exit /b 1
