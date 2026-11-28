@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"
title JPHON Launcher - Windows build

echo.
echo  JPHON Launcher - Windows build
echo  ==============================

call "%~dp0install_dependencies.bat" --dev --quiet || exit /b 1
set "PYTHON=.venv\Scripts\python.exe"

rem Read the version through a temp file (for /f strips the quotes around paths with spaces).
"%PYTHON%" -c "from core.paths import APP_VERSION; print(APP_VERSION)" > "%TEMP%\jphon_launcher_version.txt" || exit /b 1
set /p VERSION=<"%TEMP%\jphon_launcher_version.txt"
if not defined VERSION (echo  Could not read APP_VERSION. & exit /b 1)
echo  Version: %VERSION%

echo.
echo  [1/4] Running tests ...
"%PYTHON%" -m pytest -q tests || (echo  Tests failed - build stopped. & exit /b 1)

echo.
echo  [2/4] Building the application with PyInstaller ...
if exist "build\JPHONLauncher" rmdir /s /q "build\JPHONLauncher"
if exist "dist\JPHON Launcher" rmdir /s /q "dist\JPHON Launcher"
"%PYTHON%" -m PyInstaller --noconfirm --clean JPHONLauncher.spec || (echo  PyInstaller failed. & exit /b 1)

echo.
echo  [3/4] Building the setup installer with Inno Setup ...
set "ISCC="
for %%p in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do (
    if not defined ISCC if exist %%p set "ISCC=%%~p"
)
if not defined ISCC (
    echo  Inno Setup 6 was not found. The app is built in "dist\JPHON Launcher" but no setup.exe was made.
    echo  Install Inno Setup 6 from https://jrsoftware.org/isinfo.php and run this script again.
) else (
    "!ISCC!" /Q /DAppVersion=%VERSION% installer\JPHONLauncher.iss || (echo  Inno Setup failed. & exit /b 1)
)

echo.
echo  [4/4] SHA-256 checksums ...
set "OUT=dist\installer\JPHON-Launcher-Setup-%VERSION%.exe"
if exist "%OUT%" (
    "%PYTHON%" -c "import hashlib,sys;p=sys.argv[1];h=hashlib.sha256(open(p,'rb').read()).hexdigest();open(p+'.sha256','w').write(h+'  '+p.split(chr(92))[-1]+'\n');print('  '+h+'  '+p)" "%OUT%"
)

echo.
echo  Build complete:
echo    Application : dist\JPHON Launcher\JPHON Launcher.exe
if exist "%OUT%" echo    Installer   : %OUT%
echo.
echo  To publish: create a GitHub release in jijialbor/JPHONLauncher (tag v%VERSION%)
echo  and upload the installer. See docs\RELEASING.md.
if /i not "%~1"=="--quiet" pause
