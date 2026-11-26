"""AvatarCast module checker.

Usage (inside the avatarcast folder, after run.bat has created .venv once):
    .venv\\Scripts\\python check_modules.py            -> check every module
    .venv\\Scripts\\python check_modules.py voice      -> check one module
Modules: system, packages, storage, fonts, voice, writer, lipsync, video
"""
import importlib
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

GREEN, RED, YELLOW, END = "\033[92m", "\033[91m", "\033[93m", "\033[0m"
if sys.platform == "win32":
    import os
    os.system("")  # enable colours in Windows terminal

results = []


def report(name, ok, msg, hint=""):
    tag = f"{GREEN}PASS{END}" if ok is True else (f"{YELLOW}SKIP{END}" if ok is None else f"{RED}FAIL{END}")
    print(f"  [{tag}] {name}: {msg}")
    if hint and ok is not True:
        print(f"         → {hint}")
    results.append(ok)


def check_system():
    print("\n1) SYSTEM")
    v = sys.version_info
    report("Python", v >= (3, 10), f"{v.major}.{v.minor}.{v.micro}", "Install Python 3.10+ from python.org (tick 'Add to PATH')")
    ff = shutil.which("ffmpeg")
    report("FFmpeg", bool(ff), ff or "not found", "Run: winget install Gyan.FFmpeg  then reopen the terminal")


REQUIRED = {  # import name -> (pip name, minimum version)
    "fastapi": ("fastapi", "0.110"), "uvicorn": ("uvicorn", "0.29"), "python_multipart": ("python-multipart", "0.0.9"),
    "PIL": ("pillow", "10.1"), "numpy": ("numpy", "1.26"), "fontTools": ("fonttools", "4.40"),
    "uharfbuzz": ("uharfbuzz", "0.40"), "freetype": ("freetype-py", "2.4"), "anthropic": ("anthropic", "0.40"),
    "httpx": ("httpx", "0.27"), "edge_tts": ("edge-tts", "7.0"), "truststore": ("truststore", "0.9"),
    "gtts": ("gTTS", "2.5"), "espeakng_loader": ("espeakng-loader", "0.2"), "pyttsx3": ("pyttsx3", "2.90"),
    "apscheduler": ("apscheduler", "3.10"),
}


def _ver(v):
    out = []
    for p in v.split(".")[:3]:
        n = "".join(c for c in p if c.isdigit())
        out.append(int(n) if n else 0)
    return tuple(out)


def check_packages():
    print("\n2) PACKAGES & VERSIONS (requirements.txt)")
    from importlib.metadata import PackageNotFoundError, version
    missing, old, rows = [], [], []
    for mod, (pkg, minimum) in REQUIRED.items():
        try:
            importlib.import_module(mod if mod != "python_multipart" else "python_multipart")
            v = version(pkg)
            rows.append(f"{pkg} {v}")
            if _ver(v) < _ver(minimum):
                old.append(f"{pkg} {v} (need ≥ {minimum})")
        except (ImportError, PackageNotFoundError):
            missing.append(pkg)
        except Exception as e:
            missing.append(f"{pkg} ({type(e).__name__}: {e})")
    report("Python packages", not missing, "all installed" if not missing else "missing: " + ", ".join(missing),
           "Run: .venv\\Scripts\\python -m pip install -r requirements.txt")
    report("Versions", not old, ", ".join(rows) if not old else "too old: " + ", ".join(old),
           "Run: .venv\\Scripts\\python -m pip install -U -r requirements.txt")
    try:
        v = version("apscheduler")
        report("APScheduler major version", _ver(v)[0] == 3, v, "APScheduler 4 has a different API: pip install \"apscheduler<4\"")
    except Exception:
        pass


def check_storage():
    print("\n3) STORAGE (db.py, settings.py, config.py)")
    from app import db, settings
    from app.config import DATA_DIR, DEFAULT_PRESENTER_PHOTO
    db.init()
    report("Database", True, f"{DATA_DIR / 'avatarcast.db'}")
    report("Presenter photo", DEFAULT_PRESENTER_PHOTO.exists(), str(DEFAULT_PRESENTER_PHOTO), "Re-extract the zip: app/assets is missing")
    s = settings.public()
    keys = [k for k in ("gemini_api_key", "groq_api_key", "anthropic_api_key", "remote_lipsync_url", "heygen_api_key", "did_api_key") if s.get(k)]
    report("Saved settings", True, ("configured: " + ", ".join(keys)) if keys else "no keys saved yet (fine for offline test)")


def check_fonts():
    print("\n4) FONTS & TEXT LAYOUT (fonts.py) – on-screen Indian scripts")
    from app.pipeline import fonts
    for label, sample in (("English", "News"), ("Hindi", "समाचार"), ("Odia", "ଖବର")):
        path = fonts._pick(True, fonts._probe(sample)) or fonts._pick(False, fonts._probe(sample))
        report(f"{label} font", bool(path), path or "no font with this script",
               "Windows: Nirmala UI is built in. Linux/Mac: put Noto Sans fonts in app/fonts/")
    ok = fonts.SHAPING in ("raqm", "harfbuzz")
    report("Indic letter joining", ok, {"raqm": "Pillow raqm", "harfbuzz": "HarfBuzz (built-in renderer)",
                                         "basic": "NONE – Hindi/Odia text will look broken"}[fonts.SHAPING],
           "Run: .venv\\Scripts\\python -m pip install uharfbuzz freetype-py")
    if ok:
        from PIL import Image
        f = fonts.font(40, True, "ଓଡ଼ିଶା")
        im = Image.new("RGB", (400, 80), "white")
        d = fonts.Draw(im)
        d.text((10, 10), "ଓଡ଼ିଶାରେ ବାତ୍ୟା", font=f, fill="black")
        dark = int((__import__("numpy").asarray(im)[:, :, 0] < 128).sum())
        report("Odia test render", dark > 200, f"{dark} ink pixels drawn", "Font has no Odia glyphs – install Nirmala UI / Noto Sans Oriya")


def _db():
    from app import db
    db.init()


def check_voice():
    print("\n5) VOICE (tts.py)")
    _db()
    from app import settings
    from app.pipeline import tts
    out = Path(tempfile.gettempdir()) / "avatarcast_voice_test.wav"
    for lang, text in (("en", "Good evening, this is a test."), ("hi", "नमस्कार, यह एक परीक्षण है।"), ("or", "ନମସ୍କାର, ଏହା ଏକ ପରୀକ୍ଷା।")):
        try:
            eng = tts.synthesize(text, lang, "female", out, settings.get("tts_engine"))
            pcm, sr = tts.read_wav(out)
            natural = eng in tts.NATURAL
            why = " | ".join(tts.LAST_ERRORS)
            hint = ("Odia: add a free Azure Speech key+region or a Sarvam key in Settings (Microsoft's free Edge voices have no Odia)"
                    if lang == "or" else
                    "Fix: .venv\\Scripts\\python -m pip install -U edge-tts truststore; check internet/firewall/VPN (try phone hotspot)")
            report(f"Voice {lang}", True if natural else False,
                   f"engine={eng}, {len(pcm) / sr:.1f}s audio" + (f" – better engines failed: {why[:400]}" if why else ""),
                   "" if natural else hint)
        except Exception as e:
            report(f"Voice {lang}", False, str(e)[:200], "Check internet; Settings → Voice engine = Auto")
    print(f"         (listen: {out})")


def check_writer():
    print("\n6) SCRIPT WRITER (llm.py, script_gen.py)")
    _db()
    from app.pipeline import llm, script_gen
    w = llm.pick_writer()
    if not w:
        report("AI writer", None, "no key – scripts will use your text as-is",
               "Free: aistudio.google.com → Get API key → Settings → Gemini API key")
        return
    try:
        t0 = time.time()
        s = script_gen.generate({"title": "Test", "language": "en", "duration": 30, "format": "news_bulletin",
                                 "context": "The district library opened a new reading room on Monday."})
        report("AI writer", True, f"{s['generated_by']} wrote {len(s['segments'])} segments in {time.time() - t0:.0f}s")
    except Exception as e:
        report("AI writer", False, str(e)[:300], "Check the key in Settings; for Gemini quota errors try Groq")


def check_lipsync():
    print("\n7) LIP-SYNC (external.py + Kaggle notebook)")
    _db()
    from app.pipeline import external
    eng = external.pick_engine()
    if not eng:
        report("Lip-sync engine", None, "none – presenter will be a still photo",
               "Free: run the Kaggle notebook and paste LINK + TOKEN in Settings")
        return
    if eng == "remote":
        try:
            h = external.remote_health()
            report("Free GPU notebook", True, f"connected, GPU={h.get('gpu')}, queue={h.get('queue')}")
        except Exception as e:
            report("Free GPU notebook", False, str(e)[:200], "Is the Kaggle tab still running? New session = new LINK/TOKEN")
    else:
        report("Lip-sync engine", True, f"{eng} configured (not called, to save credits)")


def check_video():
    print("\n8) VIDEO ASSEMBLY (compositor.py, avatar.py, runner.py) – 15 s offline test render")
    _db()
    from app import db, runner
    from app.config import MEDIA_DIR
    try:
        t0 = time.time()
        pid = db.create_production({"title": "Module check", "language": "en", "mode": "verbatim", "avatar": "anchor_f",
                                    "context": "This is a short test of the AvatarCast video module."})
        runner.write_script(pid)
        runner.render_production(pid)
        p = db.get_production(pid)
        mp4 = MEDIA_DIR / pid / "video.mp4"
        report("Test video", mp4.exists(), f"{mp4} ({p['duration']:.0f}s video, rendered in {time.time() - t0:.0f}s)")
        print("         (it is in the Library too – delete it there when done)")
    except Exception as e:
        traceback.print_exc()
        report("Test video", False, str(e)[:200], "See the error above; usually FFmpeg missing")


def check_agent():
    print("\n9) AGENT DESK (agent.py) – offline checks, no writer quota used")
    _db()
    from app import agent, db
    from app.pipeline import llm, script_gen
    try:
        db.list_agent_runs(1)
        report("Agent runs table", True, "agent_runs is ready")
    except Exception as e:
        report("Agent runs table", False, str(e)[:200], "Restart the studio so db.init() can create the table")
    blocked = []
    for url in ("http://127.0.0.1:8000/", "http://192.168.1.1/", "file:///C:/Windows/win.ini"):
        try:
            agent._safe_url(url)
        except ValueError:
            blocked.append(url)
    report("Link guard", len(blocked) == 3, f"blocked {len(blocked)}/3 local or non-web links",
           "agent._safe_url must refuse local addresses")
    xml = b"<rss><channel><item><title>Cyclone alert</title><description>Coastal districts on watch.</description></item></channel></rss>"
    items = script_gen.parse_feed(xml)
    report("Feed reader", items.startswith("- Cyclone alert."), items[:80])
    w = llm.pick_writer()
    report("Agent writer", True if w else None, f"uses {llm.LABELS[w]}" if w else "no AI writer – the Agent desk will refuse to start",
           "" if w else "Free: aistudio.google.com → Get API key → Settings → Gemini API key")


CHECKS = {"system": check_system, "packages": check_packages, "storage": check_storage, "fonts": check_fonts,
          "voice": check_voice, "writer": check_writer, "lipsync": check_lipsync, "video": check_video,
          "agent": check_agent}

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.stdout.reconfigure(errors="replace")   # "→" and Indic text must not crash a cp1252 console or a redirect to a file
    wanted = sys.argv[1:] or list(CHECKS)
    print("AvatarCast module check")
    for name in wanted:
        if name not in CHECKS:
            print(f"unknown module '{name}'. Choose from: {', '.join(CHECKS)}")
            continue
        try:
            CHECKS[name]()
        except Exception as e:
            report(name, False, f"crashed: {e}", "Run check 'packages' first")
    fails = sum(1 for r in results if r is False)
    skips = sum(1 for r in results if r is None)
    print(f"\n{'All good!' if not fails else str(fails) + ' problem(s) – fix the FAIL lines above.'}"
          f"{f' ({skips} optional item(s) skipped)' if skips else ''}")
