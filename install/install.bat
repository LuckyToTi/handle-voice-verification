@echo off
title SVP Service Installer Enhanced

echo ========================================
echo SVP Service Installer Enhanced
echo ========================================
echo.

echo Current directory: %CD%
echo Script path: %~dp0

cd /d "%~dp0.."

echo Changed to: %CD%
echo.

if exist "dist\SVPVerificationServer.exe" (
    echo Found exe file!

    if exist "C:\Windows\System32\nssm.exe" (
        echo Found NSSM!
        echo.
        echo Installing service...

        C:\Windows\System32\nssm.exe install SVPVerificationServer "%CD%\dist\SVPVerificationServer.exe"

        if %errorlevel% equ 0 (
            echo Success!

            echo Setting working directory...
            C:\Windows\System32\nssm.exe set SVPVerificationServer AppDirectory "%CD%"

            echo Setting display name...
            C:\Windows\System32\nssm.exe set SVPVerificationServer DisplayName "SVP Verification Server"

            echo Setting auto-start...
            C:\Windows\System32\nssm.exe set SVPVerificationServer Start SERVICE_AUTO_START

            echo.
            echo ========================================
            echo Service installed successfully!
            echo ========================================
            echo.
            echo Configuration:
            echo - Service Name: SVPVerificationServer
            echo - Working Directory: %CD%
            echo - Port: 16666
            echo.
            echo Commands:
            echo   Start: net start SVPVerificationServer
            echo   Stop:  net stop SVPVerificationServer

        ) else (
            echo Failed with error %errorlevel%
        )
    ) else (
        echo NSSM not found!
    )
) else (
    echo Exe file not found!
)

echo.
pause