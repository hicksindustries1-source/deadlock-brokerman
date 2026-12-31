@echo off
rem Run once on a new PC. Installs what the overlay needs into .venv in this folder.
cd /d "%~dp0"
rem Python 3.12 first: the newest Python often has no ready-made packages yet.
set "FRESH="
if not exist ".venv\Lib\site-packages\PyQt6\QtWidgets.pyd" set "FRESH=--clear"
set "PY312=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%PY312%" ("%PY312%" -m venv %FRESH% .venv) else (py -3.12 -m venv %FRESH% .venv 2>nul || py -3 -m venv %FRESH% .venv 2>nul || python -m venv %FRESH% .venv)
if not exist ".venv\Scripts\python.exe" (
    echo Python was not found. Install Python 3.12 from python.org, then run this again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 (
    echo The install did not finish. Check the internet connection and that Python 3.12 is installed, then run this again.
    pause
    exit /b 1
)
echo Done. Start the overlay with run_brokerman.bat
pause
