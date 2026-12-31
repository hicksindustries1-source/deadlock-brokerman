@echo off
cd /d "%~dp0"
if not exist "python\python.exe" goto unzip
"python\python.exe" setup_voice.py
pause
exit /b
:unzip
echo Right-click the zip, choose Extract All, then run this from the new folder.
pause
