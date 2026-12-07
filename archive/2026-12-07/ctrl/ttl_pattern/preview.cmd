@echo off
cd /d "%~dp0..\.."
if exist "D:\python310\python.exe" (
  "D:\python310\python.exe" "%~dp0preview.py" %*
) else (
  py -3 "%~dp0preview.py" %*
)
if errorlevel 1 pause
