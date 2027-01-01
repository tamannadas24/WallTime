@echo off
cd /d "%~dp0"
"..\.venv\Scripts\python.exe" build.py
if errorlevel 1 echo Build stopped. Check the first error above.
pause
