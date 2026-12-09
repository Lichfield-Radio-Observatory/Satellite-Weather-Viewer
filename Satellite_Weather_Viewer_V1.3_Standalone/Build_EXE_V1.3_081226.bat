@echo off
rem Builds Satellite_Weather_Viewer_V1.3_081226.exe (needs: pip install pyinstaller pillow pyqt5)
cd /d "%~dp0"
python -m PyInstaller --onefile --windowed --name Satellite_Weather_Viewer_V1.3_081226 Satellite_Weather_Viewer_V1.3_081226.py
echo.
echo The program is in the dist folder.
pause
