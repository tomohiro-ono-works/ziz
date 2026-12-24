@echo off
setlocal
where py.exe >nul 2>&1
if errorlevel 1 (
    python.exe -I -u "%~dp0setup\setup_zizai.py"
) else (
    py.exe -3.14 -I -u "%~dp0setup\setup_zizai.py"
)
set "setup_status=%errorlevel%"
if not "%setup_status%"=="0" echo ziz setup failed. Check the output above.
pause
exit /b %setup_status%
