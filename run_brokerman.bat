@echo off
rem Starts him. The first time, and when something is missing, a window helps you set it up.
rem To open that window yourself: run_brokerman.bat --setup
rem Uses .venv from setup.bat when it is there, then a normal Python 3.12 install, then any Python.
cd /d "%~dp0"
set "PYW=pythonw.exe"
where pyw.exe >nul 2>nul && set "PYW=pyw.exe"
if exist "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
rem Only a .venv that setup.bat finished. An empty one would make him fail without a word.
if exist ".venv\Lib\site-packages\PyQt6\QtWidgets.pyd" if exist ".venv\Lib\site-packages\cv2\__init__.py" set "PYW=.venv\Scripts\pythonw.exe"
start "" "%PYW%" app\launcher.py %*
