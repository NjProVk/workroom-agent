@echo off
rem The engine's console without the window, in this terminal (main.py --cli).
rem It works in the folder you start it from. Arguments go to the console, for example
rem   start-cli.bat --help
setlocal
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" "%~dp0main.py" --cli %*
) else (
  python "%~dp0main.py" --cli %*
)
