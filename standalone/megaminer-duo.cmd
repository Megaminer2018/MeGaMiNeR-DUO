@echo off
setlocal
set "PATH=%~dp0runtime\python;%PATH%"
"%~dp0runtime\python\python.exe" -E -s -B -X utf8 "%~dp0start.py" %*
exit /b %errorlevel%
