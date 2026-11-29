@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Double-click "Start Stick Explainer.bat" first. & pause & exit /b 1 )
echo Starting with a console so you can see any errors...
".venv\Scripts\python.exe" app.py
echo.
echo If something went wrong, copy the text above and ask for help.
pause
