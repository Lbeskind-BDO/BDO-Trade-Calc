@echo off
cd /d "%~dp0"
echo [1/3] install packages
python -m pip install -q -r requirements-desktop.txt || goto :err
echo [2/3] PyInstaller build (onedir)
if exist build rmdir /s /q build
if exist dist\BDOTradeCalc rmdir /s /q dist\BDOTradeCalc
python -m PyInstaller --noconfirm --clean --onedir --noconsole --name BDOTradeCalc --icon app.ico ^
  --add-data "frontend\dist;frontend\dist" --add-data "data\bdo_trade_db.seed.json;data" ^
  --collect-all cloudscraper --collect-submodules uvicorn --collect-submodules webview ^
  --exclude-module tkinter --exclude-module pytest desktop_app.py || goto :err
echo [3/3] Inno Setup installer
set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if not exist "%ISCC%" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
"%ISCC%" installer.iss || goto :err
echo Done: dist_installer\BDOTradeCalcSetup.exe
pause
exit /b 0
:err
echo Build failed
pause
exit /b 1
