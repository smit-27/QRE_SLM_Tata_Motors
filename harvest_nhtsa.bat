@echo off
setlocal
cd /d "%~dp0"

set "MARKER=.done_nhtsa"
if exist "%MARKER%" (
    for /f "usebackq delims=" %%D in ("%MARKER%") do set "DONE_AT=%%D"
    echo NHTSA already completed successfully on %DONE_AT% -- nothing to do.
    echo    (delete %MARKER% if you really want to redo it)
    exit /b 0
)

if not exist ".venv\Scripts\activate.bat" (
    echo ERROR: Virtual environment not found. Run setup.bat first.
    exit /b 1
)
call ".venv\Scripts\activate.bat"
if errorlevel 1 exit /b 1

echo === NHTSA ===
python -m harvest.nhtsa --force %*
if errorlevel 1 (
    echo ERROR: NHTSA harvest failed with exit code %errorlevel%.
    exit /b %errorlevel%
)

echo %DATE% %TIME% > "%MARKER%"
echo.
echo SUCCESS -- NHTSA harvest complete. Marker written to %MARKER%.
echo    You do NOT need to run this script again.
exit /b 0
