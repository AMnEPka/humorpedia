@echo off
setlocal
cd /d "%~dp0"
py -3 -B -X utf8 connect.py
if errorlevel 1 goto done
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0schedule.ps1"
:done
pause
