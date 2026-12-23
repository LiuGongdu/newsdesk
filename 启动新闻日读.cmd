@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 "app\webdesk.py" %*
if errorlevel 1 pause
