@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -q pytest httpx -r backend\requirements.txt
python -m pytest -q
pause
