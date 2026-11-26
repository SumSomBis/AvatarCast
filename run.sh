#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
command -v ffmpeg >/dev/null || { echo "FFmpeg not found. Install it (sudo apt install ffmpeg / brew install ffmpeg)."; exit 1; }
if [ ! -d .venv ]; then
  python3 -m venv .venv
  . .venv/bin/activate
  pip install --upgrade pip
  pip install -r requirements.txt
else
  . .venv/bin/activate
fi
echo "Open http://127.0.0.1:8000"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
