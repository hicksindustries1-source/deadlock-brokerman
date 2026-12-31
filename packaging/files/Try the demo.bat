@echo off
cd /d "%~dp0"
if not exist "python\pythonw.exe" goto unzip
if exist "deadlock_portraits_cache.json" goto start
echo First time only: getting hero and item pictures. About a minute...
"python\python.exe" -c "import live_api as a; a.sync_hero_portraits(); a.sync_item_icons(verbose=False)"
:start
start "" "python\pythonw.exe" overlay.py --demo
exit /b
:unzip
echo The Brokerman is still inside the zip.
echo Right-click the zip, choose Extract All, then start him from the new folder.
pause
