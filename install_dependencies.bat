@echo off
setlocal
cd /d "%~dp0"
title JPHON Launcher - Install dependencies

set "DEV="
set "QUIET="
for %%a in (%*) do (
    if /i "%%~a"=="--dev" set "DEV=1"
    if /i "%%~a"=="--quiet" set "QUIET=1"
)

echo.
echo  JPHON Launcher - installing dependencies
echo  ----------------------------------------

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo  Python 3.10 or newer is required. Download it from https://www.python.org/downloads/
    echo  and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo  Creating virtual environment in .venv ...
    %PY% -m venv .venv || goto :fail
)

echo  Installing packages ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul || goto :fail
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail

if defined DEV (
    echo  Installing developer tools ^(pytest, PyInstaller^) ...
    ".venv\Scripts\python.exe" -m pip install -r requirements-dev.txt || goto :fail
)

echo.
echo  Done. Start the launcher with run.bat
if not defined QUIET pause
exit /b 0

:fail
echo.
echo  Installing dependencies failed. Check your internet connection and try again.
if not defined QUIET pause
exit /b 1
