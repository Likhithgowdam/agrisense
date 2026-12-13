@echo off
REM Starts the AgriSense server. Finds the Arduino automatically;
REM if none is plugged in it runs the simulator instead.
REM To force a port:  python server\app.py --port COM5
cd /d "%~dp0"
python server\app.py
pause
