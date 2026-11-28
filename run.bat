@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q -r backend\requirements.txt
python -m backend.main
pause
