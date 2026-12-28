@echo off
setlocal
py -3 -X utf8 "%~dp0start.py" %*
exit /b %errorlevel%
