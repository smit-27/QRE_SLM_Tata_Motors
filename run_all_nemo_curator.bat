@echo off
setlocal
cd /d "%~dp0"

REM Windows wrapper for run_all_nemo_curator.sh.
REM NeMo Curator and Ray require Linux (WSL2, Docker, or DGX Spark/Linux).
REM Set QRE_USE_WSL=1 to delegate execution to WSL2 automatically.

if /i "%QRE_USE_WSL%"=="1" (
    where wsl >nul 2>&1
    if errorlevel 1 (
        echo ERROR: WSL is not installed or not on PATH.
        exit /b 1
    )
    echo Delegating run_all_nemo_curator.sh to WSL...
    wsl bash run_all_nemo_curator.sh %*
    exit /b %errorlevel%
)

echo ============================================================================
echo NOTICE: NeMo Curator curation pipeline is NOT supported natively on Windows.
echo ============================================================================
echo `run_all_nemo_curator.sh` requires Linux (NeMo Curator + Ray + optional CUDA/RAPIDS).
echo.
echo Run it using one of the following supported environments:
echo   1. WSL2 (from this repo):
echo        set QRE_USE_WSL=1 ^&^& run_all_nemo_curator.bat
echo      or inside WSL:
echo        bash run_all_nemo_curator.sh
echo   2. NVIDIA NeMo Curator Docker container (Linux / DGX Spark):
echo        See DGX_SPARK_RUN_GUIDE.md
echo.
echo Supported environment variables: CONFIG, MODE, EXEC_MODE, DEDUP, TOTAL_TOKENS, CPUS
exit /b 1
