@echo off
setlocal
cd /d "%~dp0"

rem First run: create .venv and install the packages.
if not exist ".venv\Scripts\python.exe" (
    call "%~dp0install_dependencies.bat" --quiet || exit /b 1
)
".venv\Scripts\python.exe" -c "import PySide6, requests, jsonschema, packaging" >nul 2>nul
if errorlevel 1 (
    call "%~dp0install_dependencies.bat" --quiet || exit /b 1
)

rem "run.bat --console" keeps a console window open for log output.
if /i "%~1"=="--console" (
    ".venv\Scripts\python.exe" main.py
) else (
    start "" ".venv\Scripts\pythonw.exe" main.py %*
)
