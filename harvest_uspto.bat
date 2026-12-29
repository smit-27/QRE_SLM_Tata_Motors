@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist ".venv\Scripts\activate.bat" (
    echo ERROR: Virtual environment not found. Run setup.bat first.
    exit /b 1
)
call ".venv\Scripts\activate.bat"
if errorlevel 1 exit /b 1

if not defined USPTO_API_KEY (
    echo ERROR: USPTO_API_KEY is not set. Run:  set USPTO_API_KEY=your-key
    exit /b 1
)

echo === USPTO ===
python -m harvest.uspto %*
if errorlevel 1 (
    echo ERROR: USPTO harvest failed with exit code %errorlevel%.
    exit /b %errorlevel%
)

set /a TOTAL=0
for /f %%C in ('python -m harvest.uspto --list-only 2^>nul ^| find /c /v ""') do set /a TOTAL=%%C

set /a DONE=0
if exist "data\raw\uspto\_done.txt" (
    for /f %%C in ('type "data\raw\uspto\_done.txt" ^| find /c /v ""') do set /a DONE=%%C
)

echo.
if !TOTAL! gtr 0 if !DONE! geq !TOTAL! (
    echo %DATE% %TIME% > ".done_uspto"
    echo SUCCESS -- USPTO fully complete (!DONE!/!TOTAL! files). Marker written to .done_uspto.
    echo    You do NOT need to run this script again.
) else (
    echo USPTO in progress: !DONE!/!TOTAL! files done. Re-run this script to continue.
)
exit /b 0
