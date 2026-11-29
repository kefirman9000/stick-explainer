@echo off
setlocal
cd /d "%~dp0"
title Stick Explainer - install
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY ( where python >nul 2>nul && set PY=python )
if not defined PY (
  echo Python 3.10 - 3.13 is needed. Get it from https://www.python.org/downloads/
  echo During setup tick "Add python.exe to PATH", then run this again.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python environment in .venv ...
  %PY% -m venv .venv || ( echo Could not create the environment. & pause & exit /b 1 )
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt || ( echo Install failed - see the messages above. & pause & exit /b 1 )
echo.
echo Done. Start the app with run.bat
echo (Kokoro voices download about 330 MB the first time you use them.)
pause
