"""AvatarCast Studio – one platform from brief to broadcast-ready avatar video.

Run:  python -m uvicorn app.main:app --port 8000   (or run.bat / run.sh)
"""
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import features

from . import agent, db, runner, scheduler, settings
from .config import (AVATAR_PRESETS, DEFAULT_PRESENTER_PHOTO, FORMATS, LANGUAGES, MEDIA_DIR, OUTFITS, SKIN_TONES,
                     STATIC_DIR, UPLOAD_DIR)
from .pipeline import external, llm


@asynccontextmanager
async def lifespan(app):
    db.init()
    runner.start()
    scheduler.start()
    yield


app = FastAPI(title="AvatarCast Studio", lifespan=lifespan)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

ALLOWED = {".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".m4a", ".ogg"}


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/playout")
def playout():
    return FileResponse(STATIC_DIR / "playout.html")


@app.get("/api/meta")
def meta():
    return {
        "formats": FORMATS,
        "languages": {k: v["name"] for k, v in LANGUAGES.items()},
        "avatars": {k: v["name"] for k, v in AVATAR_PRESETS.items()},
        "presenter_engine": external.pick_engine(),
        "has_heygen": bool(settings.get("heygen_api_key")),
        "odia_voice": bool((settings.get("azure_speech_key") and settings.get("azure_speech_region"))
                           or settings.get("sarvam_api_key")),
        "studio_photo": settings.get("presenter_photo") or "",
        "skins": list(SKIN_TONES), "outfits": list(OUTFITS),
        "has_claude": bool(settings.get("anthropic_api_key")),
        "writer": llm.pick_writer(),
        "has_did": bool(settings.get("did_api_key")),
        "has_pexels": bool(settings.get("pexels_api_key")),
        "text_shaping": features.check("raqm"),
    }


# ---------------- settings
@app.get("/api/settings")
def get_settings():
    return settings.public()


@app.post("/api/settings")
def save_settings(values: dict = Body(...)):
    settings.save(values)
    return settings.public()


# ---------------- uploads
@app.post("/api/uploads")
async def upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"Unsupported file type {ext}")
    name = uuid.uuid4().hex[:12] + ext
    with open(UPLOAD_DIR / name, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"name": name, "url": f"/api/uploads/{name}", "original": file.filename}


@app.get("/api/presenter/default.jpg")
def default_presenter():
    p = runner.upload_path(settings.get("presenter_photo"))
    return FileResponse(p or DEFAULT_PRESENTER_PHOTO, headers={"Cache-Control": "no-cache"})


@app.get("/api/heygen/avatars")
def heygen_avatars():
    if not settings.get("heygen_api_key"):
        raise HTTPException(400, "Add a HeyGen API key first")
    try:
        return external.heygen_avatars()
    except Exception as e:
        raise HTTPException(502, f"HeyGen: {e}")


@app.get("/api/remote/health")
def remote_health():
    if not settings.get("remote_lipsync_url"):
        raise HTTPException(400, "Paste the notebook's link first")
    try:
        return external.remote_health()
    except Exception as e:
        raise HTTPException(502, f"Free GPU server not reachable: {e}")


@app.get("/api/uploads/{name}")
def get_upload(name: str):
    p = runner.upload_path(name)
    if not p:
        raise HTTPException(404)
    return FileResponse(p)


# ---------------- productions
@app.get("/api/productions")
def productions(status: str | None = None):
    return db.list_productions(status)


@app.post("/api/productions")
def create_production(brief: dict = Body(...)):
    pid = db.create_production(brief)
    return db.get_production(pid)


def _get(pid):
    p = db.get_production(pid)
    if not p:
        raise HTTPException(404, "Production not found")
    return p


@app.get("/api/productions/{pid}")
def get_production(pid: str):
    return _get(pid)


@app.put("/api/productions/{pid}/brief")
def update_brief(pid: str, brief: dict = Body(...)):
    _get(pid)
    db.update_production(pid, brief=brief, title=brief.get("title") or "Untitled")
    return _get(pid)


@app.post("/api/productions/{pid}/script")
def write_script(pid: str):
    _get(pid)
    try:
        runner.write_script(pid)
    except Exception as e:
        raise HTTPException(500, f"Script generation failed: {e}")
    return _get(pid)


@app.put("/api/productions/{pid}/script")
def save_script(pid: str, script: dict = Body(...)):
    p = _get(pid)
    if p["status"] in ("queued", "rendering"):
        raise HTTPException(409, "Currently rendering")
    if not script.get("segments"):
        raise HTTPException(400, "Script needs at least one segment")
    db.update_production(pid, script=script, title=script.get("title") or p["title"],
                         status="scripted" if p["status"] in ("draft", "scripted", "failed") else p["status"])
    return _get(pid)


@app.post("/api/productions/{pid}/render")
def render(pid: str):
    p = _get(pid)
    if not p["script"]:
        raise HTTPException(400, "Write the script first")
    if p["status"] in ("queued", "rendering"):
        raise HTTPException(409, "Already rendering")
    runner.enqueue(pid)
    return _get(pid)


@app.post("/api/productions/{pid}/approve")
def approve(pid: str, approved: bool = Body(True, embed=True)):
    p = _get(pid)
    if not p["video"]:
        raise HTTPException(400, "Nothing rendered yet")
    db.update_production(pid, status="approved" if approved else "review",
                         message="Approved for playout" if approved else "Moved back to review")
    return _get(pid)


@app.delete("/api/productions/{pid}")
def delete(pid: str):
    p = _get(pid)
    if p["status"] in ("queued", "rendering"):
        raise HTTPException(409, "Wait for the render to finish")
    db.delete_production(pid)
    shutil.rmtree(MEDIA_DIR / pid, ignore_errors=True)
    return {"ok": True}


@app.get("/api/playlist")
def playlist(mode: str = "tv"):
    """Approved items in order. mode=tv: videos only; mode=radio: radio audio only."""
    want = "radio" if mode == "radio" else "tv"
    items = [p for p in db.list_productions("approved")
             if p["video"] and ((p["brief"] or {}).get("output") == "radio") == (want == "radio")]
    items.sort(key=lambda p: p["created"])
    return [{"id": p["id"], "title": p["title"], "video": p["video"], "duration": p["duration"]} for p in items]


# ---------------- agent desk
@app.get("/api/agent/runs")
def agent_runs():
    return db.list_agent_runs()


@app.post("/api/agent/runs")
def start_agent_run(body: dict = Body(...)):
    goal = (body.get("goal") or "").strip()
    if not goal:
        raise HTTPException(400, "Describe what the agent should produce")
    brief = dict(body.get("brief") or {})
    brief.setdefault("title", "Agent production")
    try:
        rid = agent.start_run(goal, brief, auto_render=bool(body.get("auto_render", True)))
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    return db.get_agent_run(rid)


@app.get("/api/agent/runs/{rid}")
def get_agent_run(rid: str):
    r = db.get_agent_run(rid)
    if not r:
        raise HTTPException(404, "Agent run not found")
    p = db.get_production(r["production_id"])
    r["production"] = {k: p.get(k) for k in ("id", "title", "status", "progress", "message", "video")} if p else None
    return r


@app.post("/api/agent/runs/{rid}/stop")
def stop_agent_run(rid: str):
    if not db.get_agent_run(rid):
        raise HTTPException(404)
    agent.stop_run(rid)
    return {"ok": True}


# ---------------- schedules
@app.get("/api/schedules")
def schedules():
    nxt = scheduler.next_runs()
    return [{**s, "next_run": nxt.get(s["id"])} for s in db.list_schedules()]


@app.post("/api/schedules")
def create_schedule(s: dict = Body(...)):
    if not s.get("name") or "hour" not in s or "minute" not in s or not s.get("brief"):
        raise HTTPException(400, "name, hour, minute and brief are required")
    sid = db.create_schedule(s)
    scheduler.sync()
    return db.get_schedule(sid)


@app.post("/api/schedules/{sid}/toggle")
def toggle_schedule(sid: str):
    s = db.get_schedule(sid)
    if not s:
        raise HTTPException(404)
    db.update_schedule(sid, enabled=0 if s["enabled"] else 1)
    scheduler.sync()
    return db.get_schedule(sid)


@app.post("/api/schedules/{sid}/run")
def run_schedule_now(sid: str):
    if not db.get_schedule(sid):
        raise HTTPException(404)
    pid = scheduler.run_schedule(sid)
    return _get(pid)


@app.delete("/api/schedules/{sid}")
def delete_schedule(sid: str):
    db.delete_schedule(sid)
    scheduler.sync()
    return {"ok": True}
