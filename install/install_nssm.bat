@echo off
echo ========================================
echo NSSM Auto-Installer
echo ========================================
echo.

REM Check if NSSM already exists
nsm --version >nul 2>&1
if %errorlevel% equ 0 (
    echo NSSM is already installed!
    nsm --version
    pause
    exit /b 0
)

echo NSSM not found. Downloading...
echo.

REM Create temp directory
if not exist "temp" mkdir temp
cd temp

REM Download NSSM using PowerShell
powershell -Command "Invoke-WebRequest -Uri 'https://nssm.cc/release/nssm-2.24.zip' -OutFile 'nssm.zip'"

if not exist "nssm.zip" (
    echo Failed to download NSSM!
    echo Please download manually from: https://nssm.cc/download
    cd ..
    rmdir temp
    pause
    exit /b 1
)

echo Extracting...
powershell -Command "Expand-Archive -Path 'nssm.zip' -DestinationPath '.'"

REM Copy correct version to System32 (check for both nsm.exe and nssm.exe)
if exist "nssm-2.24\win64\nssm.exe" (
    echo Copying 64-bit version (nssm.exe)...
    copy "nssm-2.24\win64\nssm.exe" "C:\Windows\System32\"
) else if exist "nssm-2.24\win64\nsm.exe" (
    echo Copying 64-bit version (nsm.exe)...
    copy "nssm-2.24\win64\nsm.exe" "C:\Windows\System32\"
) else if exist "nssm-2.24\win32\nssm.exe" (
    echo Copying 32-bit version (nssm.exe)...
    copy "nssm-2.24\win32\nssm.exe" "C:\Windows\System32\"
) else if exist "nssm-2.24\win32\nsm.exe" (
    echo Copying 32-bit version (nsm.exe)...
    copy "nssm-2.24\win32\nsm.exe" "C:\Windows\System32\"
) else (
    echo ERROR: Neither nsm.exe nor nssm.exe found in extracted files!
    cd ..
    rmdir /s /q temp
    pause
    exit /b 1
)

REM Cleanup
cd ..
rmdir /s /q temp

echo.
echo Verifying installation...
nsm --version >nul 2>&1
if %errorlevel% equ 0 (
    echo SUCCESS: NSSM (nsm.exe) installed successfully!
) else (
    nssm --version >nul 2>&1
    if %errorlevel% equ 0 (
        echo SUCCESS: NSSM (nssm.exe) installed successfully!
    ) else (
        echo ERROR: Installation failed
    )
)

echo.
pause