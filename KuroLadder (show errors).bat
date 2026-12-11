@echo off
cd /d "%~dp0"
echo Starting KuroLadder with errors shown. Close this window to quit the app.
"runtime\python.exe" -m kuroladder
echo.
echo KuroLadder stopped.
pause
