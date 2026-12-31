@echo off
cd /d "%~dp0"
if not exist "python\pythonw.exe" goto unzip
start "" "python\pythonw.exe" -E -s app\launcher.py --setup
exit /b
:unzip
echo The Brokerman is still inside the zip.
echo Right-click the zip, choose Extract All, then start him from the new folder.
pause
