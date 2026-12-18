@echo off
rem Windows: double-click this file to start Global Awareness. Needs Python 3.12 or newer from python.org
rem (tick "Add python.exe to PATH" in its installer) and an internet connection the first time.
rem NOT TESTED ON WINDOWS: it was written but could only be run on Linux. If it fails, please tell us the message.
cd /d "%~dp0backend"
set PORT=8000
where py >nul 2>nul
if %errorlevel%==0 (set PY=py -3) else (set PY=python)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 (
  echo Python 3.12 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)
if not exist .venv\Scripts\python.exe %PY% -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
python -m app.cli init-db
python -m app.cli seed
python -m app.cli org-import ..\data\organizations\listings.json --reviewer "AI-assisted research, not a human review"
echo.
echo Global Awareness is starting. Open this address in your browser:  http://127.0.0.1:%PORT%
echo Close this window (or press Ctrl+C) to stop it.
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port %PORT%
pause
