# AvatarCast Studio – project memory for Claude Code

One-platform AI news video studio for radio/Doordarshan-style newsrooms: brief → AI script → voice → lip-synced realistic presenter (fictional AI anchor in a maroon saree) → branded MP4 → editor approval → playout. Owner: Sumeet (Windows PC, Python 3.14). Main demo: an Odia cyclone-alert bulletin, "Odisha Samachar".

## Run & check
- Start: `run.bat` (creates `.venv`, installs `requirements.txt`, upgrades edge-tts, serves http://127.0.0.1:8000).
- Manual start: `.venv\Scripts\python -m uvicorn app.main:app --port 8000`
- Health check: `.venv\Scripts\python check_modules.py [system|packages|storage|fonts|voice|writer|lipsync|video|agent]`. Prints PASS/FAIL/SKIP per module with the fix for each FAIL.
- Data (DB, uploads, rendered videos) lives in `data/`. Never delete it. Use the `AVATARCAST_DATA` env var to point tests at a temp folder.
- Rebuild the Kaggle notebook after editing `gpu_server/*`: `python gpu_server/build_notebook.py` → `AvatarCast_Free_LipSync.ipynb`

## Layout
- `app/agent.py` Agent desk: AI producer loop (one JSON tool call per step via `llm.write`, so any writer works) with tools read_feed / read_page (public URLs only) / save_facts / write_script / review_script (AI editor + language & length checks) / render_video / finish. Max 14 steps, 2 revisions, stops after 3 tool errors in a row. Agents never approve. Runs stored in the `agent_runs` table; schedules with `brief.agentic` run through it.
- **Radio output** (`brief.output = "radio"`, TV is the default): `runner._render_radio` → `pipeline/radio.py` voices the script, mixes optional music, normalises to EBU R128 (-23 LUFS) and writes `audio.mp3` (stored in the `video` field), `audio.wav` (48 kHz) and `subtitles.srt`. No presenter or images. The script prompt gets radio rules plus a spoken "read by an AI-generated voice" line when `ai_disclosure` is on. `/api/playlist?mode=radio` and `/playout?mode=radio` keep radio separate from TV playout.
- `app/main.py` FastAPI routes · `runner.py` render queue · `scheduler.py` APScheduler 3.x (keep `<4`) · `db.py` SQLite · `settings.py` (env vars override DB, `SECRET` keys masked as `••••xxxx`) · `config.py` (languages, voices, sizes)
- `app/pipeline/`: `llm.py` (writers) · `script_gen.py` (prompt, JSON parsing, language check) · `tts.py` (voices) · `external.py` (HeyGen, D-ID, remote Kaggle server, local command, Pexels) · `compositor.py` (frames → FFmpeg, 1280×720@25, H.264/AAC + SRT) · `avatar.py` (illustrated anchor) · `fonts.py` (Indic text)
- `app/static/` vanilla JS UI (`index.html`, `app.js`, `styles.css`, `playout.html`). Run `node --check app/static/app.js` after edits.
- `gpu_server/`: `lipsync_server.py` (FastAPI job API, X-Token auth, 20 s audio chunks), `run_sadtalker.py` (sys.path + NumPy 2 shim + `torch.load(weights_only=False)`), `setup_sadtalker.py` (no version pins; patches basicsr for Python 3.12+)

## Design rules / gotchas
- **Writers:** Gemini free tier (auto-picks a Flash model via ListModels, falls back on 404/429/503), Groq (auto-picks a live model, retries without JSON mode on `json_validate_failed`, `reasoning_effort=low` for gpt-oss), Claude (paid). Don't hard-code model IDs: Groq retired `llama-3.3-70b-versatile`.
- **Script language:** enforced via the Unicode-script share (`script_share`) with one firm retry. Verbatim mode refuses English text for an Indic language.
- **Voice order:** azure (key + region, default `centralindia`) → sarvam (`bulbul:v3`, `od-IN`) → edge (free, **no Odia**) → gtts → espeak/pyttsx3 (robotic). Voices are chosen from live voice lists (`pick_voice`). Unconfigured engines raise `NotConfigured` and are reported in `LAST_ERRORS`. A robotic voice must always produce the visible "⚠ ROBOTIC BACKUP VOICE" status.
- **Indic text:** on Windows Pillow has no raqm (it needs a FriBiDi DLL), so `fonts.py` uses a HarfBuzz + FreeType `ShapedDraw`. Always draw with `fonts.Draw(im)`, never `ImageDraw.Draw`, in the compositor.
- **Lip-sync:** the presenter video maps 1:1 onto the timeline (body audio from the first word to the last segment). The remote Kaggle LINK and TOKEN change every session.
- **Safety:** keep the AI-presenter label on by default, editor approval on for news, and a fictional presenter (real faces only with consent). Never store API keys outside settings.
- **Network:** `app/__init__.py` injects truststore (campus HTTPS inspection).

## Status (late Oct 2026)
- Working on the PC: script writing, video assembly, Kaggle SadTalker lip-sync ("presenter: realistic (remote)").
- Odia voice: Azure Speech F0 set up; the region must be saved, otherwise it falls back to robotic.
- Python 3.14 + newest libs audit: 17/17 test groups pass (see `AUDIT_REPORT.md`).
- Next: multi-user login, usage limits, Docker, cloud deploy (Mumbai) + domain to make it a public website.

## User preferences
- Brief, direct answers. Prefers ready-to-use outputs: full files, copy-paste code, exact click steps.
- Explain Windows steps plainly (double-click `run`, cmd commands with `.venv\Scripts\python`).
