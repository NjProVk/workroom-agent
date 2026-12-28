@echo off
rem workroom: Workroom Agent in this terminal, in the folder you are in (bin/workroom on macOS and Linux). workroom help says the rest.
if exist "%~dp0..\.venv\Scripts\python.exe" goto start
echo Run "%~dp0..\setup.bat" first ("%~dp0..\setup.bat" --console: without the window). 1>&2
exit /b 1
:start
rem -E: PYTHONHOME and PYTHONPATH of your terminal are for your programs; the agent's commands get them all the same.
rem The last line, so that its exit code is this one's.
"%~dp0..\.venv\Scripts\python.exe" -E "%~dp0..\main.py" --terminal %*
