# AvatarCast Studio – Module-by-module setup

Set the app up one module at a time and **check each module before moving on**.
Every module ends with a check command. It prints **PASS**, **SKIP** (optional, not set up yet) or **FAIL** (with the fix).

```
Brief → [Script writer] → [Voice] → [Lip-sync] → [Video assembly] → Review → Playout
                       (Storage · Settings · Fonts underneath everything)
```

Total time: about 30–40 minutes the first time.

---

## Module 0 – Prerequisites (one time, 10 min)

| Tool | How |
|---|---|
| **Python 3.10+** | python.org/downloads → **Download Python** → run it → tick **"Add python.exe to PATH"** → **Install Now** |
| **FFmpeg** (video engine) | Press **Windows key**, type `cmd`, press Enter, then run `winget install Gyan.FFmpeg`. **Close the window** afterwards. |
| VS Code (optional) | code.visualstudio.com – only needed if you want to read or edit the code |

**Check:** open a **new** cmd window and run:
```
python --version
ffmpeg -version
```
Both must print a version. If one says "not recognized", reinstall it (Python: tick *Add to PATH*), then open a **new** cmd window.

---

## Module 1 – Install & start the app (`run.bat`, `requirements.txt`, `app/main.py`)
**What it is:** `run.bat` creates a private Python environment (`.venv`), installs the libraries listed in `requirements.txt` and starts the web server (`app/main.py`).

1. Unzip `AvatarCast-Studio.zip` to an easy place, e.g. `Documents\avatarcast`.
2. Open the folder and double-click **`run`** (Windows Batch File).
   - The first time it takes 2–5 minutes ("Installing…").
   - If you see "Windows protected your PC", click **More info → Run anyway**.
3. The browser opens **http://127.0.0.1:8000**. Keep the black window open: it *is* the server.

**Check** – open a **second** terminal in the folder: click the folder's address bar, type `cmd` and press Enter. Then run:
```
.venv\Scripts\python check_modules.py system packages
```
✅ Expect: Python PASS, FFmpeg PASS, Python packages PASS.

> All later checks use the same second terminal: `.venv\Scripts\python check_modules.py <module>`

---

## Module 2 – Storage & Settings (`app/db.py`, `app/settings.py`, `app/config.py`)
**What it is:** saves productions, schedules and keys in `data\avatarcast.db`; uploads and videos go in `data\uploads` and `data\media`.

1. In the browser, click **⚙ Settings**.
2. Under **Default branding**, set the *Channel name* (e.g. "Odisha Samachar"), pick a colour and optionally upload a logo.
3. Click **Save settings** and reload the page. The values should still be there.

**Check:**
```
.venv\Scripts\python check_modules.py storage
```
✅ Database PASS, Presenter photo PASS.

> Back up the **`data`** folder; it holds everything you create. When updating the app, keep this folder.

---

## Module 3 – Fonts (`app/pipeline/fonts.py`)
**What it is:** chooses fonts so Hindi, Odia and other scripts display correctly in headlines, captions and the ticker. On Windows, the built-in **Nirmala UI** font covers all Indian scripts.

**Check:**
```
.venv\Scripts\python check_modules.py fonts
```
✅ English, Hindi and Odia font PASS. *(If a line FAILs on Windows: Settings app → Personalization → Fonts → search "Nirmala" → install.)*

---

## Module 4 – Voice (`app/pipeline/tts.py`)
**What it is:** converts the script into speech. Engines are tried in this order: **Azure Speech → Sarvam AI → Microsoft Edge (free, no key) → Google → robotic offline backup**. Voices come from each service's live voice list, so a renamed voice can't break it.

| Language | Free natural voice |
|---|---|
| English, Hindi, Bengali, Tamil, Telugu, Marathi | Works with no key (Microsoft Edge voices) |
| **Odia** | **Needs a key:** Azure Speech (free tier) or Sarvam AI. Microsoft's free Edge voices have **no Odia**. |

**For Odia – Azure Speech, free (about 10 minutes):**
1. Go to **portal.azure.com**. Sign up with **Azure for Students** using your college email; no credit card is needed.
2. Click **Create a resource**, search **Speech**, then click **Create**.
   - Region: **Central India**
   - Pricing tier: **Free F0**
   - Click **Review + create → Create**.
3. Open the resource and go to **Keys and Endpoint**. Copy **KEY 1** and the **Location/Region** (`centralindia`).
4. In the studio, go to **Settings → Azure Speech key / Region**, paste both, and click **Save settings**.

*(Alternative: a Sarvam AI key from dashboard.sarvam.ai → Settings → Sarvam AI key.)*

**Check:**
```
.venv\Scripts\python check_modules.py voice
```
✅ Expect PASS for en, hi and or, with `engine=edge` (en, hi) and `engine=azure` or `sarvam` (or).
❌ FAIL shows the exact reason. *Cannot connect / SSL / timeout* means your network is blocking the voice service; try a phone hotspot.

---

## Module 5 – Script writer (`app/pipeline/llm.py`, `app/pipeline/script_gen.py`)
**What it is:** turns your brief (facts, format, language, length) into a broadcast script with headlines, on-screen points, ticker lines and a fact-check list. **Free with Gemini.**

1. Go to **aistudio.google.com**, sign in, click **Get API key → Create API key** and copy the key (`AIza…`).
2. In Studio **Settings → AI services**:
   - **Script writer:** Google Gemini (free tier)
   - **Gemini API key:** paste it
   - Leave *Gemini model* empty (it picks the best free model automatically)
   - **Save settings**
3. *(Optional backup)* At **console.groq.com → API Keys**, create a key and paste it into *Groq API key*.

**Check:**
```
.venv\Scripts\python check_modules.py writer
```
✅ `Gemini (gemini-…-flash) wrote N segments`.

**Try it in the app:** **+ New production** → type 2–3 short news paragraphs in *Context* → choose language **Odia** or **Hindi** → **Write script →**. Edit any line in the script editor, then click **Save**.

---

## Module 6 – Video assembly (`app/pipeline/compositor.py`, `app/runner.py`, `app/pipeline/avatar.py`)
**What it is:** builds the final MP4: studio set, presenter window, story panel, headline bar, captions, scrolling ticker, logo, intro and outro. `runner.py` runs all the steps in the background.

**Check (renders a 15-second offline test video):**
```
.venv\Scripts\python check_modules.py video
```
✅ `Test video PASS (… rendered in Ns)`.

**Try it in the app:** with the script from Module 5, click **Generate video →**. Without lip-sync set up yet, the saree presenter appears as a **still photo**, and the status message says *"NO lip-sync"*. That's expected until Module 7.

---

## Module 7 – Lip-sync on a free GPU (`AvatarCast_Free_LipSync.ipynb`, `gpu_server/`, `app/pipeline/external.py`)
**What it is:** the notebook runs **SadTalker** on Kaggle's free GPU and gives you a public LINK. The studio (`external.py`) sends the presenter photo and the voice track there, and gets back the presenter speaking with lip movement, head motion and blinks.

**One-time Kaggle setup**
1. Sign up at **kaggle.com**, then go to your profile → **Settings → Phone verification** and verify (required for GPU and Internet).

**Every session**
2. **Create → New Notebook → File → Import Notebook** → upload `AvatarCast_Free_LipSync.ipynb`.
3. Right panel → **Session options**: set **Accelerator = GPU T4 x2** and **Internet = On**.
4. **Run All**. Wait about 5 minutes:
   - Cell 1 shows the GPU name.
   - Cell "2. Install…" sets up SadTalker.
   - Cell 3 prints the **LINK** and **TOKEN**.
   - Cell 4 runs a self-test and shows a short talking video plus **"Self-test OK"**.
   - Cell 5 keeps the session alive. Leave the tab open.
5. In Studio **Settings → Realistic presenter**:
   - **Lip-sync engine:** Free GPU – Kaggle/Colab notebook
   - Paste the **LINK** and **TOKEN**
   - Choose a *Quality*: **High** (sharper face, slower) or **Fast**
   - Click **Test** (you should see "Connected ✓ GPU: Tesla T4"), then **Save settings**

**Check:**
```
.venv\Scripts\python check_modules.py lipsync
```
✅ `Free GPU notebook: connected, GPU=Tesla T4`.

**Try it:** open your production → **Generate video** again. The progress shows *"Free GPU: animating presenter…"* (about 3–6 minutes per minute of narration). The status ends with *"presenter: realistic (remote)"*.

> Limits: about 30 GPU hours a week on Kaggle; each session lasts at most 12 hours; **a new session means a new LINK and TOKEN**.

---

## Module 8 – Review & Playout (`app/static/playout.html`)
**What it is:** editors approve videos; the Playout screen loops every approved video fullscreen (for a TV-out PC or OBS).

1. Video step → watch it → **✓ Approve for playout**. Download the **MP4** or **SRT** subtitles if needed.
2. Click **▶ Playout screen** (left menu) → **Start playout (fullscreen)**.
3. **Library** shows all productions; filter by *Needs review* or *Approved*.

✅ Works when your approved video plays and loops.

---

## Module 9 – Schedules / automatic bulletins (`app/scheduler.py`)
**What it is:** automatically makes a programme at a fixed time, e.g. every day at 19:00, from an RSS news feed.

1. **+ New production** → fill in the brief → in *RSS feed*, paste a news feed URL (e.g. a newspaper's RSS link).
2. Click **Save as daily schedule…** → set the name, time and days → **Create schedule**.
3. On the **Schedules** page, click **Run now** to test it immediately.
4. Leave *Auto-approve* **off** for news, so an editor checks each one before air.

> The laptop must be on, `run` must be open, and (for lip-sync) the Kaggle notebook must be running at the scheduled time.

---

## Module 10 – Optional upgrades
| Upgrade | How |
|---|---|
| Sharper presenter photo | Download the full-size image from Canva → Settings → *Studio presenter photo* |
| Your own presenter | Upload a front-facing photo (only with the person's written consent) |
| Free stock photos in the story panel | pexels.com/api → free key → Settings → *Pexels API key* |
| Best-quality lip-sync (paid) | HeyGen or D-ID key in Settings |

---

## Final check (everything at once)
```
.venv\Scripts\python check_modules.py
```
✅ Ends with **"All good!"** (SKIPs are optional items you haven't set up).

## Daily routine
1. Double-click **`run`**.
2. *(For a talking presenter)* Kaggle → open the notebook → **Run All** → paste the new LINK and TOKEN in Settings → **Test** → **Save**.
3. **+ New production** → **Write script** → edit → **Generate video** → **Approve** → **Playout**.

## Troubleshooting
| Problem | Module | Fix |
|---|---|---|
| `run` closes immediately | 1 | Install Python with *Add to PATH*, and FFmpeg; then run again |
| "FFmpeg not found" | 0 | `winget install Gyan.FFmpeg`, close and reopen the window |
| Boxes instead of Hindi/Odia letters | 3 | Install the Nirmala UI font |
| Robotic voice | 4 | Run `check_modules.py voice` and read the reason. Odia needs an Azure/Sarvam key; for other languages, the network is blocking Microsoft (try a hotspot) |
| Hindi/Odia letters look broken | 3 | `check_modules.py fonts` must show "Indic letter joining: PASS" |
| "Gemini: all models refused" | 5 | Free daily quota used up – wait until about 12:30 PM IST, or switch to Groq |
| "NO lip-sync" in status | 7 | Kaggle notebook not running, or the LINK isn't saved |
| "Free GPU server not reachable" | 7 | Kaggle session ended → Run All → paste the new LINK and TOKEN |
| "wrong token" | 7 | Copy the TOKEN from cell 3 again |
| Kaggle self-test error | 7 | GPU and Internet must be **On**; Run All again; send me the error text |
