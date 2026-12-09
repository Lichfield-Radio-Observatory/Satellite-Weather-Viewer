@echo off
rem Satellite Weather Viewer V1.3 (081226) - stand-alone launcher
cd /d "%~dp0"
set PROG=Satellite_Weather_Viewer_V1.3_081226.py
for %%P in ("%USERPROFILE%\radioconda\python.exe" "C:\ProgramData\radioconda\python.exe" "%USERPROFILE%\miniforge3\python.exe" "%USERPROFILE%\miniconda3\python.exe" "%USERPROFILE%\anaconda3\python.exe") do (
  if exist %%P ( %%P "%PROG%" %* & goto :eof )
)
where py >nul 2>nul && ( py -3 "%PROG%" %* & goto :eof )
where python >nul 2>nul && ( python "%PROG%" %* & goto :eof )
echo Python not found. Install radioconda or Python 3, then:  pip install pillow pyqt5
pause
