@echo off
setlocal enabledelayedexpansion

title PyMusic Setup
cd /d "%~dp0"

echo ============================================
echo           PyMusic Automatic Setup
echo ============================================
echo.

:: 1. Check for Python
where py >nul 2>&1
if %errorlevel% equ 0 (
    set "PYTHON_CMD=py"
) else (
    where python >nul 2>&1
    if %errorlevel% equ 0 (
        set "PYTHON_CMD=python"
    ) else (
        echo [ERROR] Python was not found in PATH.
        echo Please install Python from https://www.python.org/downloads/
        echo and make sure to check "Add Python to PATH".
        pause
        exit /b 1
    )
)

echo [1/4] Using Python command: %PYTHON_CMD%

:: 2. Create virtual environment if it does not exist
if not exist "venv\Scripts\python.exe" (
    echo [2/4] Creating virtual environment in .\venv ...
    %PYTHON_CMD% -m venv venv
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Virtual environment already exists, reusing it.
)

:: 3. Upgrade pip and install requirements
echo [3/4] Installing dependencies from requirements.txt ...
venv\Scripts\python.exe -m pip install --upgrade pip
if exist "requirements.txt" (
    venv\Scripts\python.exe -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to install dependencies from requirements.txt.
        pause
        exit /b 1
    )
) else (
    echo [WARNING] requirements.txt not found in project root. Skipping pip install.
)

:: 4. Download latest yt-dlp.exe to project root
echo [4/4] Downloading latest yt-dlp.exe ...
curl -L -sS -o yt-dlp.exe "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
if %errorlevel% neq 0 (
    echo [WARNING] curl failed, trying PowerShell...
    powershell -NoProfile -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe' -OutFile 'yt-dlp.exe'"
    if %errorlevel% neq 0 (
        echo [ERROR] Failed to download yt-dlp.exe. Please download it manually.
        pause
        exit /b 1
    )
)

echo.
echo ============================================
echo              Setup complete!
echo ============================================
echo.
echo To run PyMusic inside the virtual environment:
echo     venv\Scripts\python.exe main.py
echo.
echo Note: Make sure ffmpeg is installed or placed
echo       in the project root for MP3 conversion.
echo.
pause
