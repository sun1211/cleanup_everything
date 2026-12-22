@echo off
rem Launcher for Windows: runs clean_dump with the Python launcher or python.
setlocal
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
where py >nul 2>nul && (py -3 -m cleandump %* & exit /b %ERRORLEVEL%)
where python >nul 2>nul && (python -m cleandump %* & exit /b %ERRORLEVEL%)
echo clean_dump needs Python 3.11 or newer: https://www.python.org/downloads/ 1>&2
exit /b 2
