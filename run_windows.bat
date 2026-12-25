@echo off
rem Double-click to install (first run only) and start the ForeTwin web console.
cd /d "%~dp0"
if exist ".venv\Scripts\foretwin-console.exe" goto run
echo Installing, first run only ...
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -e .
if errorlevel 1 goto failed
:run
".venv\Scripts\foretwin-console.exe" web %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo The console could not start. See the message above. Python 3.12 or newer is required.
pause
exit /b 1
