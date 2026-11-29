@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title Stick Explainer
set "VPY=.venv\Scripts\python.exe"
if exist "%VPY%" goto check_reqs

echo ==================================================
echo   Setting up Stick Explainer (first time only)
echo   This window does everything. Just wait.
echo ==================================================
echo.
call :find_python
if defined PY goto make_venv
echo Python isn't installed yet. Installing it for you...
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
call :find_python
if defined PY goto make_venv
echo.
echo Couldn't install Python automatically, so the download page is opening.
echo Install it, TICK "Add python.exe to PATH", then double-click this file again.
start "" https://www.python.org/downloads/
pause
exit /b 1

:make_venv
echo Using %PY%
echo Making the app's own Python folder...
"%PY%" -m venv .venv
if not exist "%VPY%" (
  echo Something went wrong making the .venv folder. Try again, or ask for help with the message above.
  pause
  exit /b 1
)

:check_reqs
fc /b requirements.txt .venv\req_installed.txt >nul 2>nul && goto check_ollama
echo.
echo Installing the parts the app needs. First time takes a few minutes...
"%VPY%" -m pip install --upgrade pip -q
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Install failed. Check your internet connection and double-click this file again.
  pause
  exit /b 1
)
copy /y requirements.txt .venv\req_installed.txt >nul

:check_ollama
where ollama >nul 2>nul && goto start
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" goto start
echo.
echo The app uses Ollama (free) to write the scripts, and it isn't installed.
choice /c YN /m "Install Ollama now"
if errorlevel 2 goto start
winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
if errorlevel 1 start "" https://ollama.com/download

:start
start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0

:find_python
set "PY="
for %%V in (3.12 3.13 3.11 3.10) do (
  if not defined PY for /f "delims=" %%P in ('py -%%V -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%P"
)
for %%V in (312 313 311 310) do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
)
if not defined PY for /f "delims=" %%P in ('where python 2^>nul') do (
  if not defined PY "%%P" -c "import sys; assert (3,10) <= sys.version_info[:2] <= (3,13)" >nul 2>nul && set "PY=%%P"
)
exit /b 0
