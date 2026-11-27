@echo off
rem Pack Workroom Agent for Linux (Manjaro/Arch) into dist\AgentSim-*-linux-*.tar.gz
rem   build.bat                 program only
rem   build.bat --with-data     also chats, notes and settings (no API key)
rem   build.bat --help          all options
setlocal
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" packaging\build_release.py %*
if errorlevel 1 (
  echo.
  echo Build failed. See the error above.
  pause
  exit /b 1
)
echo.
echo Copy the archive from the dist folder to the Linux machine, then:
echo   tar -xzf AgentSim-*.tar.gz ^&^& cd AgentSim ^&^& ./install.sh
pause
