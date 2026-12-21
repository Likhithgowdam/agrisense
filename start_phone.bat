@echo off
REM Starts AgriSense so the phone app can reach it over Wi-Fi.
cd /d "%~dp0"
echo.
echo In the phone app, enter this laptop's address (IPv4 below) like  http://192.168.1.5:8000
ipconfig | findstr /i "IPv4"
echo.
if exist ".venv\Scripts\python.exe" (".venv\Scripts\python.exe" server\app.py --host 0.0.0.0) else (python server\app.py --host 0.0.0.0)
pause
