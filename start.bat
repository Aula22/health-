@echo off
rem Windows: double-click this file to build Global Awareness and show it in your browser. Needs Python 3.12 or newer from python.org
rem (tick "Add python.exe to PATH" in its installer) and an internet connection the first time.
rem NOT TESTED ON WINDOWS: it was written but could only be run on Linux. If it fails, please tell us the message.
cd /d "%~dp0"
set PORT=8000
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 (
  echo Python 3.12 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
if not exist backend\.venv\Scripts\python.exe %PY% -m venv backend\.venv
call backend\.venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r tools\requirements.txt
python tools\export_static.py --out _site
echo.
echo Global Awareness is ready. Open this address in your browser:  http://127.0.0.1:%PORT%
echo Close this window (or press Ctrl+C) to stop it.
python -m http.server %PORT% --bind 127.0.0.1 --directory _site
pause
