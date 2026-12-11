@echo off
cd /d "%~dp0"
if not exist "runtime\pythonw.exe" (
  echo The runtime folder is missing. Unzip the whole KuroLadder folder again.
  pause
  exit /b 1
)
start "" "runtime\pythonw.exe" -m kuroladder
