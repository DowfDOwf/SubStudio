@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Build SubStudio v1.1.0 (Modern UI) ===
if not exist "venv" python -m venv venv
call venv\Scripts\activate.bat
pip install -q --upgrade pip
pip install -q -r requirements.txt pyinstaller
pyinstaller --noconfirm --onedir --windowed --name SubStudio --icon=assets\icon.ico --add-data "assets;assets" --collect-data faster_whisper --collect-data ctranslate2 --collect-data rapidocr_onnxruntime --hidden-import winocr --collect-all customtkinter app.py
echo.
if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" (
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
    echo Installer ready in dist_installer\
) else (
    echo Exe ready in dist\SubStudio\SubStudio.exe
)
pause
