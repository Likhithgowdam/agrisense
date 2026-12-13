@echo off
REM One-time setup: installs the Python libraries the project needs.
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
echo.
echo Setup finished. Double-click start_demo.bat to run the dashboard.
pause
