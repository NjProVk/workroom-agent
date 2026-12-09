@echo off
rem The engine's console without the window, in this terminal (main.py --cli).
rem It works in the folder you start it from. Arguments go to the console, for example
rem   start-cli.bat --help
rem Without the .venv setup.bat makes, it takes the Python on PATH, looked up on PATH alone: a bare
rem "python" is looked for in the current folder first, and a python.cmd in a project someone
rem else wrote would run in its place.
setlocal
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" (
  set "PY="
  for %%P in (python.exe) do set "PY=%%~$PATH:P"
)
if not defined PY (
  echo Python was not found. Run setup.bat first. 1>&2
  exit /b 1
)
"%PY%" "%~dp0main.py" --cli %*
