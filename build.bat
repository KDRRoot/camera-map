@echo off
rem Build dist\CameraMap.exe (single file). Requires Python 3.11+ via the "py" launcher.
cd /d "%~dp0"

set PY=py -3
py -3.14 --version >nul 2>&1 && set PY=py -3.14

%PY% -m pip install -r requirements.txt || goto :error
%PY% -m PyInstaller --noconfirm --clean --onefile --windowed --name CameraMap --collect-data customtkinter --collect-data tkintermapview main.py || goto :error

echo.
echo Done: dist\CameraMap.exe
echo Copy it to the USB drive. cameras.csv and settings.json are created next to it on first run.
exit /b 0

:error
echo Build FAILED.
exit /b 1