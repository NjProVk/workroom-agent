@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto failure
".venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-engine.txt
if errorlevel 1 goto failure
rem The MCP servers that come with the app run on packages of their own (scripts/vendor_mcp.py).
rem pip would compare them with the app's packages and say "ERROR" where nothing is wrong.
for %%s in (network browser desktop-pilot machine-pilot) do (
  ".venv\Scripts\python.exe" -m pip install --upgrade --no-warn-conflicts --target mcp-servers\%%s\packages -r mcp-servers\%%s\requirements.txt
  if errorlevel 1 echo %%s's packages were not installed; the app works without it.
)
rem In a git checkout: every commit is checked for private files first (scripts/check_private.py).
if exist ".git" git config core.hooksPath .githooks >nul 2>nul
echo.
echo Ready. Run start.bat (the window) or start-cli.bat (the console without it)
exit /b 0
:failure
echo Setup failed. See the error above.
pause
exit /b 1
