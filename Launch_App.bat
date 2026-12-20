@echo off
setlocal enabledelayedexpansion
title Construction Asset Processor

:: Change directory to this script's folder
cd /d "%~dp0"

echo ============================================================
echo   Construction Asset Processor - Desktop Launcher
echo ============================================================
echo Directory: %~dp0
echo.

:: Detect Python executable
set "PYTHON_EXE="
if exist ".venv312\Scripts\python.exe" (
    set "PYTHON_EXE=.venv312\Scripts\python.exe"
) else if exist ".venv\Scripts\python.exe" (
    set "PYTHON_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PYTHON_EXE=venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo Using Python: !PYTHON_EXE!
echo Starting application...
echo.

"!PYTHON_EXE!" main.py

if errorlevel 1 (
    echo.
    echo ============================================================
    echo [ERROR] The application stopped unexpectedly (Exit code: %errorlevel%).
    echo See above for diagnostic traceback.
    echo ============================================================
    pause
)
