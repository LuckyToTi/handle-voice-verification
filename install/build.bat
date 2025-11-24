@echo off
echo ========================================
echo SVP Server Build Tool (Simple Version)
echo ========================================
echo.

REM Change to parent directory
cd /d "%~dp0.."

echo Working directory: %CD%
echo.

REM Check virtual environment
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found!
    pause
    exit /b 1
)

echo Found virtual environment
echo.

REM Define Python executable
set PYTHON_EXE=%CD%\.venv\Scripts\python.exe
set PIP_EXE=%CD%\.venv\Scripts\pip.exe

echo Using: %PYTHON_EXE%
echo.

REM Clean old build
if exist "build" rmdir /s /q build
if exist "dist" rmdir /s /q dist

echo Creating fixed server file...
echo.

REM Create the fixed server file manually
echo import os > voiceprint_server_fixed.py
echo import sys >> voiceprint_server_fixed.py
echo import asyncio >> voiceprint_server_fixed.py
echo. >> voiceprint_server_fixed.py
echo # Set project root path >> voiceprint_server_fixed.py
echo if getattr(sys, 'frozen', False): >> voiceprint_server_fixed.py
echo     PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))) >> voiceprint_server_fixed.py
echo else: >> voiceprint_server_fixed.py
echo     PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__)) >> voiceprint_server_fixed.py
echo. >> voiceprint_server_fixed.py
echo os.chdir(PROJECT_ROOT) >> voiceprint_server_fixed.py
echo. >> voiceprint_server_fixed.py
echo # Add to sys.path >> voiceprint_server_fixed.py
echo if PROJECT_ROOT not in sys.path: >> voiceprint_server_fixed.py
echo     sys.path.insert(0, PROJECT_ROOT) >> voiceprint_server_fixed.py
echo. >> voiceprint_server_fixed.py
echo # Import modules >> voiceprint_server_fixed.py
echo from voiceprint_server_svp import main as svp_main >> voiceprint_server_fixed.py
echo. >> voiceprint_server_fixed.py
echo if __name__ == "__main__": >> voiceprint_server_fixed.py
echo     asyncio.run(svp_main()) >> voiceprint_server_fixed.py

echo Fixed server file created
echo.

REM Check if FFmpeg exists
if exist "ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe" (
    echo Found FFmpeg, bundling with executable...
    set FFMPEG_ARG=--add-data="ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe;ffmpeg.exe"
) else (
    echo WARNING: FFmpeg not found
    set FFMPEG_ARG=
)

echo.
echo Building SVP Server...
echo.

REM Build command
%PYTHON_EXE% -m PyInstaller ^
    --onefile ^
    --name=SVPVerificationServer ^
    --console ^
    --clean ^
    --noconfirm ^
    --add-data="voiceprint_verifier.py;voiceprint_verifier.py" ^
    --add-data="voiceprint_protocol_svp.py;voiceprint_protocol_svp.py" ^
    --add-data="logger_config.py;logger_config.py" ^
    --add-data="audio_converter.py;audio_converter.py" ^
    %FFMPEG_ARG% ^
    voiceprint_server_fixed.py

echo.
if exist "dist\SVPVerificationServer.exe" (
    echo ===== BUILD SUCCESS! =====
    echo.
    for %%I in ("dist\SVPVerificationServer.exe") do (
        echo Output: dist\SVPVerificationServer.exe
        echo Size: %%~zI bytes
    )

    REM Copy FFmpeg to dist directory if available
    if exist "ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe" (
        echo Copying FFmpeg to dist...
        copy "ffmpeg-master-latest-win64-gpl-shared\bin\ffmpeg.exe" "dist\ffmpeg.exe" >nul
        echo FFmpeg copied
    )

    REM Create logs directory
    if not exist "logs" mkdir logs

    echo.
    echo Build complete!
    echo.
    echo Next steps:
    echo 1. net stop SVPVerificationServer
    echo 2. install\install_working_enhanced.bat
    echo 3. net start SVPVerificationServer

) else (
    echo ===== BUILD FAILED! =====
)

echo.
pause