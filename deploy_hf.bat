@echo off
REM One-click deploy of AgriSense to Hugging Face Spaces
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if not exist %PY% set PY=python
%PY% -m pip install -q --upgrade huggingface_hub
%PY% -c "from huggingface_hub import HfApi; HfApi().whoami()" 2>nul || %PY% -c "from huggingface_hub import login; login()"
%PY% deploy\deploy_hf.py %*
pause
