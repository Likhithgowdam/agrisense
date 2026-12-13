#!/bin/sh
# Starts the AgriSense server (auto-detects the Arduino, otherwise simulates).
cd "$(dirname "$0")"
python3 server/app.py "$@"
