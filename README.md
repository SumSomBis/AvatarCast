# AvatarCast Studio

One platform for broadcasters (radio/TV, e.g. AIR or Doordarshan-style newsrooms) to go from a brief to a
broadcast-ready avatar video – no hopping between ChatGPT, voice apps and video apps.

**Brief → AI script (editable) → voice → animated presenter → branded video → approval → automatic playout.**

## What it does
- **Brief**: title, format (bulletin, documentary, explainer, PSA), language, length, tone, audience, facts/context, sources, optional RSS feed.
- **Script**: Claude writes a broadcast script in the chosen language using only the facts given, splits it into segments with on-screen headlines, bullet points and ticker lines, and lists claims an editor should verify. Without an API key it uses your text as-is.
- **Voice**: Azure Speech (free F0 tier) or Sarvam AI for all Indian languages **including Odia**; Microsoft Edge neural voices (free, no key) for English, Hindi, Bengali, Tamil, Telugu and Marathi (Edge has no Odia); then Google gTTS; then a robotic offline backup (eSpeak NG), with a clear warning on the video. Voices are picked from each service's live voice list.
- **Indian-script text**: headlines, captions and the ticker use proper letter joining. Pillow raqm is used where available; otherwise the built-in HarfBuzz renderer (Windows).
- **Presenter (realistic, default)**: a photo-realistic Indian woman news anchor in a maroon saree (a fictional, AI-generated person) is built in. The studio voices the script itself, then sends one photo and one narration track to a lip-sync engine, which returns her speaking it with natural head movement and blinks:
  - **HeyGen** (cloud, best quality): animates the photo, or use one of HeyGen's stock avatars ("Browse" in Settings).
  - **D-ID** (cloud): animates the photo.
  - **Local model** (free, needs an NVIDIA GPU): SadTalker / MuseTalk / Wav2Lip via a command template.
  - Without any of these, the photo is shown still (no lip-sync), and the video message says so.
  - Replace the presenter in Settings → Studio presenter photo, or for a single production on the brief page. Only use a real person's photo with their written consent.
  - An illustrated cartoon anchor is still available as an offline option.
- **Video**: 1280×720 MP4 with studio set, channel logo/colour, story panel (your images, Pexels stock photos or animated bullet points), lower third, subtitles, scrolling ticker, intro/outro, background music, "AI-generated presenter" label. SRT subtitles exported too.
- **Review & playout**: editors approve videos; the Playout screen (`/playout`) loops all approved videos fullscreen – connect that PC to the broadcast chain or capture it in OBS.
- **Schedules**: e.g. every day at 19:00, pull the RSS feed, write, voice and render the bulletin automatically (held for editor approval unless auto-approve is on).
- **Agent desk** (🤖 tab): give an AI producer a goal and optional source links. It reads feeds and public pages, saves a sourced fact sheet, writes the script, has an AI editor check facts, language and length, revises up to twice, then renders. Works with any configured writer (Gemini, Groq or Claude). Agents never approve – the video still waits for a human editor. Can also run as a daily schedule.

## Run it
Requirements: Python 3.10+ and FFmpeg.

**Windows**: install FFmpeg once (`winget install Gyan.FFmpeg`), then double-click `run.bat`.
**macOS/Linux**: `brew install ffmpeg` or `sudo apt install ffmpeg`, then `./run.sh`.

The studio opens at http://127.0.0.1:8000. Go to **Settings** and add:
- Anthropic API key (console.anthropic.com) – for AI script writing.
- Optional: D-ID key (realistic photo presenter), Pexels key (free stock photos).

Manual start: `pip install -r requirements.txt` then `python -m uvicorn app.main:app --port 8000`.

## Project layout
```
app/
  main.py            FastAPI routes (UI, productions, uploads, schedules, agent runs, settings, playlist)
  agent.py           Agent desk: AI producer tool loop + AI editor review
  runner.py          background render queue
  scheduler.py       recurring productions (APScheduler)
  db.py, settings.py SQLite storage, settings (env vars override: ANTHROPIC_API_KEY, DID_API_KEY, PEXELS_API_KEY, CLAUDE_MODEL)
  pipeline/
    script_gen.py    brief → script (Claude / verbatim), RSS ingestion
    tts.py           voice engines + lip-sync envelope
    avatar.py        procedural presenter sprites
    compositor.py    frame composition → FFmpeg (H.264/AAC)
    external.py      D-ID and Pexels
    fonts.py         font picking for Indian scripts
  static/            web UI (index.html, app.js, styles.css, playout.html)
data/                database, uploads and rendered videos (created on first run)
```

## Notes
- News: keep editor approval on. The writer is told to use only supplied facts, but a human must check before air.
- Label AI presenters on air (on by default) and follow your broadcaster's and the government's rules on synthetic media.
- Speed: a 2-minute bulletin renders in roughly 1 minute on a normal laptop.
- On-screen Indian-language text uses Nirmala UI on Windows; on Linux/macOS add Noto fonts to `app/fonts/`.
- **Better default photo**: the bundled presenter image is a 768 px upscale. Download the full-resolution original (1264 px) from Canva and upload it in Settings → Studio presenter photo for sharper lip-sync.
- Cost: HeyGen and D-ID bill per minute of video. The whole programme is sent as ONE clip per render, so a 2-minute bulletin uses about 2 minutes of credit.
- Local SadTalker example (Settings → Local model command, working directory = your SadTalker folder):
  `python inference.py --source_image {image} --driven_audio {audio} --result_dir {outdir} --still --preprocess full --enhancer gfpgan`
  The newest .mp4 written to {outdir} (or the file at {out}) is used.
