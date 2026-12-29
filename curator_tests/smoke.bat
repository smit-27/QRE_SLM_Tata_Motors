@echo off
setlocal
cd /d "%~dp0\.."

REM Windows wrapper for curator_tests/smoke.sh.
REM The end-to-end curation smoke test invokes qre_curate.curate_source (NeMo Curator + Ray),
REM which requires Linux (WSL2, Docker, or DGX Spark/Linux).
REM Set QRE_USE_WSL=1 to delegate execution to WSL2 automatically.

if /i "%QRE_USE_WSL%"=="1" (
    where wsl >nul 2>&1
    if errorlevel 1 (
        echo ERROR: WSL is not installed or not on PATH.
        exit /b 1
    )
    echo Delegating curator_tests/smoke.sh to WSL...
    wsl bash curator_tests/smoke.sh %*
    exit /b %errorlevel%
)

echo ============================================================================
echo NOTICE: Curation smoke test is NOT supported natively on Windows.
echo ============================================================================
echo `curator_tests/smoke.sh` requires Linux (NeMo Curator + Ray).
echo.
echo Run it using one of the following supported environments:
echo   1. WSL2:
echo        set QRE_USE_WSL=1 ^&^& curator_tests\smoke.bat
echo      or inside WSL:
echo        bash curator_tests/smoke.sh
echo   2. NVIDIA NeMo Curator Docker container (Linux / DGX Spark)
echo.
echo For Windows-native harvesting tests, run:
echo   python -m harvest.selftest
echo   python -m harvest.netcheck
exit /b 1
