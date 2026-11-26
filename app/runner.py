"""Background render queue (one job at a time)."""
import queue
import shutil
import subprocess
import threading
import traceback

from . import db, settings
from .config import DEFAULT_PRESENTER_PHOTO, MEDIA_DIR, UPLOAD_DIR, WORK_DIR
from .pipeline import compositor, external, radio, script_gen, tts

_q = queue.Queue()
_started = False


def start():
    global _started
    if not _started:
        threading.Thread(target=_worker, daemon=True).start()
        _started = True


def enqueue(pid):
    db.update_production(pid, status="queued", progress=0, message="Waiting in queue")
    _q.put(pid)


def _worker():
    while True:
        pid = _q.get()
        try:
            render_production(pid)
        except Exception as e:
            traceback.print_exc()
            db.update_production(pid, status="failed", message=str(e)[:500])
        finally:
            _q.task_done()


def upload_path(name):
    if not name:
        return None
    p = (UPLOAD_DIR / name).resolve()
    return str(p) if p.parent == UPLOAD_DIR.resolve() and p.exists() else None


def brief_with_defaults(brief):
    b = dict(brief)
    for k in ("channel_name", "channel_color", "ai_disclosure"):
        if not b.get(k):
            b[k] = settings.get(k)
    if not b.get("logo") and settings.get("channel_logo"):
        b["logo"] = settings.get("channel_logo")
    return b


def render_production(pid):
    p = db.get_production(pid)
    brief = brief_with_defaults(p["brief"])
    script = p["script"]
    if not script:
        raise RuntimeError("Write the script first")
    db.update_production(pid, status="rendering", progress=2, message="Preparing")

    def progress(pct, msg=""):
        db.update_production(pid, progress=int(pct), message=msg)

    job = WORK_DIR / pid
    shutil.rmtree(job, ignore_errors=True)
    job.mkdir(parents=True)
    out = MEDIA_DIR / pid

    brief["logo_path"] = upload_path(brief.get("logo"))
    brief["music_path"] = upload_path(brief.get("music"))
    lang = brief.get("language", "en")
    if brief.get("avatar") in (None, "", "photo"):
        brief["avatar"] = "realistic"
    gender = brief.get("voice_gender") or ("male" if brief.get("avatar") == "anchor_m" else "female")
    rate = float(brief.get("speech_rate") or 1.0)
    engine = settings.get("tts_engine")
    if brief.get("output") == "radio":
        return _render_radio(pid, brief, script, job, out, lang, gender, rate, engine, progress)

    pool =[x for x in (upload_path(n) for n in brief.get("images") or []) if x]
    segs = script["segments"]

    # realistic presenter: production photo > studio default photo (Settings) > bundled saree presenter
    brief["presenter_photo"] = (upload_path(brief.get("photo")) or upload_path(settings.get("presenter_photo"))
                                or str(DEFAULT_PRESENTER_PHOTO))
    engine_name = external.pick_engine() if brief["avatar"] == "realistic" else None

    def make_presenter(body_wav):
        if not engine_name:
            return None
        return external.make_talking_video(engine_name, brief["presenter_photo"], body_wav, job, progress)

    media, engines, voice_errors = [], set(), set()
    pi = 0
    for i, seg in enumerate(segs):
        progress(5 + 25 * i / len(segs), f"Voice & visuals for segment {i + 1}/{len(segs)}")
        m = {}
        # visual for the story panel
        img = upload_path(seg.get("image"))
        if not img and pool and 0 < i < len(segs) - 1:
            img, pi = pool[pi % len(pool)], pi + 1
        if not img and seg.get("image_query") and 0 < i < len(segs) - 1:
            try:
                img = external.pexels_image(seg["image_query"], job / f"stock_{i}.jpg")
            except Exception:
                img = None
        m["image"] = img
        wav = job / f"seg_{i}.wav"
        engines.add(tts.synthesize(seg["narration"], lang, gender, wav, engine, rate))
        if tts.LAST_ERRORS:
            voice_errors.update(tts.LAST_ERRORS)
        m["wav"] = str(wav)
        media.append(m)

    res = compositor.render(script, brief, media, out, progress, make_presenter)
    shutil.rmtree(job, ignore_errors=True)
    status = "approved" if brief.get("auto_approve") else "review"
    db.update_production(
        pid, status=status, progress=100, duration=res["duration"],
        video=f"/media/{pid}/video.mp4", srt=f"/media/{pid}/subtitles.srt", thumb=f"/media/{pid}/thumb.jpg",
        message=_robotic_note(engines, voice_errors)
                + f"Done · voice: {', '.join(sorted(engines))} · presenter: "
                + {"talking": f"realistic ({engine_name})", "still": "realistic photo, NO lip-sync – add a HeyGen/D-ID key or local model in Settings",
                   "illustrated": "illustrated"}[res["presenter_mode"]] + (" · auto-approved" if status == "approved" else " · awaiting editor approval"),
    )


def _robotic_note(engines, voice_errors):
    if not engines & tts.ROBOTIC:
        return ""
    return (f"⚠ ROBOTIC BACKUP VOICE used – the natural Microsoft/Google voice failed: {' | '.join(sorted(voice_errors))[:300]} "
            "– check internet/firewall, then run check_modules.py voice · ")


def _render_radio(pid, brief, script, job, out, lang, gender, rate, engine, progress):
    """Radio: voice every segment, then mix and level the audio – no presenter, no images, no video."""
    segs = script["segments"]
    wavs, engines, voice_errors = [], set(), set()
    for i, seg in enumerate(segs):
        progress(5 + 70 * i / len(segs), f"Voicing segment {i + 1}/{len(segs)}")
        wav = job / f"seg_{i}.wav"
        engines.add(tts.synthesize(seg["narration"], lang, gender, wav, engine, rate))
        voice_errors.update(tts.LAST_ERRORS)
        wavs.append(wav)
    res = radio.render(script, brief, wavs, out, progress)
    shutil.rmtree(job, ignore_errors=True)
    status = "approved" if brief.get("auto_approve") else "review"
    db.update_production(
        pid, status=status, progress=100, duration=res["duration"],
        video=f"/media/{pid}/audio.mp3", srt=f"/media/{pid}/subtitles.srt", thumb="",
        message=_robotic_note(engines, voice_errors) + f"Done · radio audio (MP3 + broadcast WAV) · voice: "
                + ", ".join(sorted(engines)) + (" · auto-approved" if status == "approved" else " · awaiting editor approval"),
    )


def write_script(pid):
    p = db.get_production(pid)
    brief = brief_with_defaults(p["brief"])
    script = script_gen.generate(brief)
    db.update_production(pid, script=script, title=script["title"], status="scripted",
                         message=f"Script by {script.get('generated_by')}")
    return script
