@echo off
REM Pixel Studio Launcher
REM Launches the Pixel Studio drawing application

echo Starting Pixel Studio...
echo.

REM Change to the directory where the script is located
cd /d "%~dp0"

REM Launch Python script
python main.py

REM If there's an error, pause so user can see it
if errorlevel 1 (
    echo.
    echo Error launching Pixel Studio!
    echo Make sure Python and Pillow are installed.
    echo.
    pause
)
