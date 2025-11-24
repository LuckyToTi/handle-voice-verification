@echo off
setlocal enabledelayedexpansion
echo ========================================
echo SVP Service Uninstaller
echo ========================================
echo.

REM Check administrator privileges
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Administrator privileges required!
    echo Please right-click and "Run as administrator"
    pause
    exit /b 1
)

echo Uninstalling SVPVerificationServer service...
echo.

REM Stop service if running
net stop SVPVerificationServer >nul 2>&1

REM Use full path for NSSM
set NSSM_PATH=C:\Windows\System32\nssm.exe

set SERVICE_REMOVED=0

if exist "%NSSM_PATH%" (
    echo Using NSSM to remove service...
    "%NSSM_PATH%" remove SVPVerificationServer confirm
    if %errorlevel% equ 0 (
        echo Service removed successfully using NSSM!
        set SERVICE_REMOVED=1
    ) else (
        echo NSSM could not remove service (may not exist)
        echo Checking with sc.exe...
        sc query SVPVerificationServer >nul 2>&1
        if !errorlevel! neq 0 (
            echo Service does not exist - nothing to remove
            set SERVICE_REMOVED=1
        ) else (
            echo Service exists, removing with sc.exe...
            sc delete SVPVerificationServer >nul 2>&1
            if !errorlevel! equ 0 (
                echo Service removed using sc.exe!
                set SERVICE_REMOVED=1
            ) else (
                echo Failed to remove service
            )
        )
    )
) else (
    echo NSSM not found. Using sc.exe...
    sc query SVPVerificationServer >nul 2>&1
    if %errorlevel! neq 0 (
        echo Service does not exist - already removed
        set SERVICE_REMOVED=1
    ) else (
        sc delete SVPVerificationServer >nul 2>&1
        if %errorlevel% equ 0 (
            echo Service removed successfully!
            set SERVICE_REMOVED=1
        ) else (
            echo Failed to delete service
        )
    )
)

if !SERVICE_REMOVED! equ 1 (
    echo.
    echo ✓ Service uninstalled successfully!
) else (
    echo.
    echo ⚠ Service uninstallation may have failed
)

echo.
echo Service uninstallation complete.
echo.
pause