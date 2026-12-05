@echo off
REM Compila StreamMonitor.exe en la carpeta dist\
REM Requisitos: python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name StreamMonitor ^
  --icon icon.ico ^
  --add-data "sound.wav;." ^
  --add-data "icon.ico;." ^
  --collect-all customtkinter ^
  bot_discord.py
if errorlevel 1 exit /b 1
echo.
echo Listo: dist\StreamMonitor.exe
