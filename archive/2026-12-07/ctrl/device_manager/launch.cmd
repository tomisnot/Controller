@echo off
cd /d "%~dp0..\.."
if exist "D:\python310\pythonw.exe" (
  start "" "D:\python310\pythonw.exe" "%~dp0launch.py" %*
) else (
  py -3 "%~dp0launch.py" %*
)
