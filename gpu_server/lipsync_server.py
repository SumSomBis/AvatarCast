"""AvatarCast free lip-sync server – runs SadTalker on a free Kaggle / Colab GPU.

The studio sends one presenter photo + one narration WAV, this returns an MP4 of the
photo speaking (head motion, blinks, lip-sync). Jobs are async because public tunnels
time out long requests.

Env: LIPSYNC_TOKEN (required), SADTALKER_DIR, LIPSYNC_WORK, LIPSYNC_PORT
"""
import glob
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse

TOKEN = os.environ["LIPSYNC_TOKEN"]
ST_DIR = Path(os.environ.get("SADTALKER_DIR", "SadTalker")).resolve()
WORK = Path(os.environ.get("LIPSYNC_WORK", "/tmp/lipsync")).resolve()
WORK.mkdir(parents=True, exist_ok=True)
RUNNER = Path(__file__).resolve().parent / "run_sadtalker.py"

QUALITY = {
    "hq": ["--size", "256", "--enhancer", "gfpgan"],
    "fast": ["--size", "256"],
}

app = FastAPI(title="AvatarCast lip-sync")
jobs: dict = {}
q: "queue.Queue[str]" = queue.Queue()


def _auth(tok):
    if tok != TOKEN:
        raise HTTPException(401, "bad token")


def _gpu():
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=10).stdout.strip() or "none"
    except Exception:
        return "none"


GPU = _gpu()


@app.get("/health")
def health(x_token: str = Header(default="")):
    _auth(x_token)
    return {"ok": True, "gpu": GPU, "queue": q.qsize(),
            "running": sum(1 for j in jobs.values() if j["status"] == "running")}


@app.post("/jobs")
async def create(image: UploadFile = File(...), audio: UploadFile = File(...), quality: str = Form("hq"),
                 x_token: str = Header(default="")):
    _auth(x_token)
    jid = uuid.uuid4().hex[:12]
    d = WORK / jid
    d.mkdir(parents=True)
    img = d / ("face" + (Path(image.filename or "").suffix.lower() or ".jpg"))
    aud = d / "audio.wav"
    img.write_bytes(await image.read())
    aud.write_bytes(await audio.read())
    jobs[jid] = {"status": "queued", "created": time.time(), "dir": str(d), "image": str(img), "audio": str(aud),
                 "quality": quality if quality in QUALITY else "hq", "stage": "", "error": None, "video": None}
    q.put(jid)
    return {"id": jid}


@app.get("/jobs/{jid}")
def status(jid: str, x_token: str = Header(default="")):
    _auth(x_token)
    j = jobs.get(jid)
    if not j:
        raise HTTPException(404)
    return {k: j[k] for k in ("status", "stage", "error")} | {"elapsed": round(time.time() - j["created"])}


@app.get("/jobs/{jid}/video")
def video(jid: str, x_token: str = Header(default="")):
    _auth(x_token)
    j = jobs.get(jid)
    if not j or not j["video"]:
        raise HTTPException(404)
    return FileResponse(j["video"], media_type="video/mp4", filename="presenter.mp4")


CHUNK_SEC = int(os.environ.get("LIPSYNC_CHUNK_SEC", "20"))   # exact multiple of 1/25 s keeps frames aligned
MAX_FACE_PX = 512


def _ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _prepare_image(src, dst):
    """Downscale the presenter photo: SadTalker keeps every full-size frame in RAM."""
    from PIL import Image
    im = Image.open(src).convert("RGB")
    im.thumbnail((MAX_FACE_PX, MAX_FACE_PX), Image.LANCZOS)
    im.save(dst, quality=95)
    return str(dst)


def _split_audio(src, d):
    """Cut the narration into CHUNK_SEC pieces (16 kHz mono WAV) so memory stays small for long bulletins."""
    parts_dir = d / "parts"
    parts_dir.mkdir(exist_ok=True)
    _ffmpeg("-i", src, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-f", "segment",
            "-segment_time", str(CHUNK_SEC), str(parts_dir / "part_%03d.wav"))
    return sorted(parts_dir.glob("part_*.wav"))


def _sadtalker(j, image, audio, res, label):
    cmd = [sys.executable, str(RUNNER), "--driven_audio", str(audio), "--source_image", image,
           "--result_dir", str(res), "--still", "--preprocess", "full", *QUALITY[j["quality"]]]
    log_lines = []
    p = subprocess.Popen(cmd, cwd=ST_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    for line in p.stdout:
        line = line.strip().split("\r")[-1].strip()
        if line:
            log_lines.append(line)
            j["stage"] = f"{label}: {line[:70]}"
    p.wait()
    vids = sorted(glob.glob(str(res / "*.mp4")), key=os.path.getmtime)
    if p.returncode != 0 or not vids:
        if p.returncode in (-9, 137):
            raise RuntimeError(f"{label}: SadTalker was killed – the GPU machine ran out of memory. "
                               "Choose Quality = Fast in Settings, or make the bulletin shorter.")
        errors = [ln for ln in log_lines if "it/s" not in ln and "%|" not in ln]
        raise RuntimeError(f"{label}: SadTalker failed:\n" + "\n".join(errors[-15:]))
    return vids[-1]


def _run(jid):
    j = jobs[jid]
    d = Path(j["dir"])
    image = _prepare_image(j["image"], d / "face_small.jpg")
    parts = _split_audio(j["audio"], d)
    clips = []
    for i, part in enumerate(parts):
        clips.append(_sadtalker(j, image, part, d / f"results_{i:03d}", f"part {i + 1}/{len(parts)}"))
    if len(clips) == 1:
        return clips[0]
    j["stage"] = "joining parts"
    lst = d / "clips.txt"
    lst.write_text("".join(f"file '{c}'\n" for c in clips))
    out = d / "presenter.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-r", "25", "-an", str(out))
    return str(out)


def worker():
    while True:
        jid = q.get()
        j = jobs[jid]
        j["status"] = "running"
        try:
            j["video"] = _run(jid)
            j["status"] = "done"
            print(f"[lipsync] job {jid} done in {time.time() - j['created']:.0f}s", flush=True)
        except Exception as e:
            j["status"], j["error"] = "error", str(e)[-1500:]
            print(f"[lipsync] job {jid} failed: {j['error']}", flush=True)
        # forget jobs older than 3 hours
        for old in [k for k, v in jobs.items() if time.time() - v["created"] > 3 * 3600]:
            shutil.rmtree(jobs[old]["dir"], ignore_errors=True)
            jobs.pop(old, None)


threading.Thread(target=worker, daemon=True).start()

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("LIPSYNC_PORT", "7860")), log_level="warning")
