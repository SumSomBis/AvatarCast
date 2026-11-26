@echo off
cd /d "%~dp0"
where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo FFmpeg not found. Install it with:  winget install Gyan.FFmpeg
  echo then close and reopen this window.
  pause
  exit /b 1
)
if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
echo Checking libraries...
python -m pip install --upgrade pip -q
python -m pip install -r requirements.txt -q
python -m pip install --upgrade edge-tts -q
if errorlevel 1 (
  echo.
  echo Library install FAILED - scroll up for the red error, send a screenshot.
  pause
  exit /b 1
)
start "" http://127.0.0.1:8000
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause
