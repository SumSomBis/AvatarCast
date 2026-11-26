"""Realistic talking-head engines + Pexels stock photos.

Every engine gets the SAME input: one presenter photo + one narration WAV (the whole programme),
and returns one lip-synced MP4. The voice is always the studio's own TTS, so all engines sound alike.

  heygen  – HeyGen API: talking photo (your photo) or one of HeyGen's stock avatars (avatar ID)
  did     – D-ID API: talking photo
  remote  – FREE: our SadTalker notebook running on a free Kaggle/Colab GPU, reached through its public link
  local   – any open-source model on your own GPU (SadTalker, MuseTalk, Wav2Lip, LivePortrait…)
            via a command template, e.g.
            python C:/SadTalker/inference.py --source_image {image} --driven_audio {audio} --result_dir {outdir} --still --preprocess full --enhancer gfpgan
"""
import glob
import os
import shlex
import subprocess
import time
from pathlib import Path

import httpx

from .. import settings

DID = os.environ.get("DID_BASE_URL", "https://api.d-id.com")
HEYGEN = os.environ.get("HEYGEN_BASE_URL", "https://api.heygen.com")
HEYGEN_UPLOAD = os.environ.get("HEYGEN_UPLOAD_URL", "https://upload.heygen.com")

ENGINES = ("heygen", "did", "remote", "local")


def available():
    return {
        "heygen": bool(settings.get("heygen_api_key")),
        "did": bool(settings.get("did_api_key")),
        "remote": bool(settings.get("remote_lipsync_url")),
        "local": bool(settings.get("local_presenter_cmd")),
    }


def pick_engine():
    choice = settings.get("presenter_engine") or "auto"
    av = available()
    if choice in ENGINES:
        return choice if av[choice] else None
    for e in ENGINES:
        if av[e]:
            return e
    return None


def make_talking_video(engine, photo, wav, work_dir, progress=lambda p, m="": None):
    work_dir = Path(work_dir)
    out = work_dir / "presenter.mp4"
    mp3 = work_dir / "narration.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-b:a", "128k", str(mp3)], check=True)
    if engine == "heygen":
        return heygen_talk(photo, mp3, out, progress)
    if engine == "did":
        return did_talk(photo, mp3, out, progress)
    if engine == "remote":
        return remote_talk(photo, wav, out, progress)
    if engine == "local":
        return local_talk(photo, wav, out, progress)
    raise ValueError(f"Unknown presenter engine {engine}")


def _download(url, out):
    with httpx.stream("GET", url, timeout=300, follow_redirects=True) as r:
        r.raise_for_status()
        with open(out, "wb") as f:
            for chunk in r.iter_bytes():
                f.write(chunk)
    return out


def _mime(p):
    return {"png": "image/png", "webp": "image/webp"}.get(Path(p).suffix.lower().lstrip("."), "image/jpeg")


# ------------------------------------------------------------------ D-ID
def _did_headers():
    return {"Authorization": f"Basic {settings.get('did_api_key')}", "accept": "application/json"}


def did_talk(photo, mp3, out, progress, timeout=1800):
    h = _did_headers()
    progress(36, "D-ID: uploading photo and narration")
    with open(photo, "rb") as f:
        r = httpx.post(f"{DID}/images", headers=h, files={"image": (Path(photo).name, f, _mime(photo))}, timeout=120)
    r.raise_for_status()
    image_url = r.json()["url"]
    with open(mp3, "rb") as f:
        r = httpx.post(f"{DID}/audios", headers=h, files={"audio": ("narration.mp3", f, "audio/mpeg")}, timeout=300)
    r.raise_for_status()
    audio_url = r.json()["url"]
    body = {"source_url": image_url, "script": {"type": "audio", "audio_url": audio_url},
            "config": {"stitch": True, "fluent": True}}
    r = httpx.post(f"{DID}/talks", headers=h, json=body, timeout=60)
    r.raise_for_status()
    tid = r.json()["id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(5)
        s = httpx.get(f"{DID}/talks/{tid}", headers=h, timeout=60).json()
        st = s.get("status")
        progress(38, f"D-ID: animating presenter ({st}, {int(time.time() - t0)} s)")
        if st == "done":
            return _download(s["result_url"], out)
        if st in ("error", "rejected"):
            raise RuntimeError(f"D-ID: {s.get('error') or s}")
    raise TimeoutError("D-ID took too long")


# ------------------------------------------------------------------ HeyGen
def _hg_headers(extra=None):
    return {"X-Api-Key": settings.get("heygen_api_key"), "accept": "application/json", **(extra or {})}


def heygen_avatars():
    r = httpx.get(f"{HEYGEN}/v2/avatars", headers=_hg_headers(), timeout=60)
    r.raise_for_status()
    data = r.json().get("data") or {}
    out = [{"id": a.get("avatar_id"), "name": a.get("avatar_name"), "gender": a.get("gender"),
            "preview": a.get("preview_image_url"), "type": "avatar"} for a in data.get("avatars") or []]
    out += [{"id": a.get("talking_photo_id"), "name": a.get("talking_photo_name"), "preview": a.get("preview_image_url"),
             "type": "talking_photo"} for a in data.get("talking_photos") or []]
    return out


def heygen_talk(photo, mp3, out, progress, timeout=3600):
    progress(36, "HeyGen: uploading narration")
    with open(mp3, "rb") as f:
        r = httpx.post(f"{HEYGEN_UPLOAD}/v1/asset", headers=_hg_headers({"Content-Type": "audio/mpeg"}), content=f.read(), timeout=300)
    r.raise_for_status()
    audio_id = r.json()["data"]["id"]

    avatar_id = (settings.get("heygen_avatar_id") or "").strip()
    if avatar_id:  # a stock/custom HeyGen avatar chosen in Settings
        kind = "talking_photo" if avatar_id.startswith("tp:") else "avatar"
        avatar_id = avatar_id.removeprefix("tp:")
        character = ({"type": "avatar", "avatar_id": avatar_id, "avatar_style": "normal"} if kind == "avatar"
                     else {"type": "talking_photo", "talking_photo_id": avatar_id})
    else:          # animate our presenter photo
        progress(37, "HeyGen: uploading presenter photo")
        with open(photo, "rb") as f:
            r = httpx.post(f"{HEYGEN_UPLOAD}/v1/talking_photo", headers=_hg_headers({"Content-Type": _mime(photo)}),
                           content=f.read(), timeout=120)
        r.raise_for_status()
        character = {"type": "talking_photo", "talking_photo_id": r.json()["data"]["talking_photo_id"]}

    body = {"video_inputs": [{"character": character, "voice": {"type": "audio", "audio_asset_id": audio_id},
                              "background": {"type": "color", "value": "#0f1e40"}}],
            "dimension": {"width": 720, "height": 720}}
    r = httpx.post(f"{HEYGEN}/v2/video/generate", headers=_hg_headers({"Content-Type": "application/json"}), json=body, timeout=60)
    r.raise_for_status()
    j = r.json()
    if j.get("error"):
        raise RuntimeError(f"HeyGen: {j['error']}")
    vid = j["data"]["video_id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(8)
        s = httpx.get(f"{HEYGEN}/v1/video_status.get", params={"video_id": vid}, headers=_hg_headers(), timeout=60).json()
        d = s.get("data") or {}
        st = d.get("status")
        progress(38, f"HeyGen: animating presenter ({st}, {int(time.time() - t0)} s)")
        if st == "completed":
            return _download(d["video_url"], out)
        if st == "failed":
            raise RuntimeError(f"HeyGen: {d.get('error')}")
    raise TimeoutError("HeyGen took too long")


# ------------------------------------------------------------------ free GPU server (Kaggle / Colab notebook)
def _remote():
    base = (settings.get("remote_lipsync_url") or "").strip().rstrip("/")
    return base, {"X-Token": (settings.get("remote_lipsync_token") or "").strip()}


def remote_health():
    base, h = _remote()
    r = httpx.get(f"{base}/health", headers=h, timeout=20)
    if r.status_code == 401:
        raise RuntimeError("wrong token – copy the TOKEN printed by the notebook")
    r.raise_for_status()
    return r.json()


def remote_talk(photo, wav, out, progress, timeout=5400):
    base, h = _remote()
    # 16 kHz mono WAV: small upload, and exactly what SadTalker reads
    wav16 = Path(out).parent / "narration16k.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-ar", "16000", str(wav16)], check=True)
    progress(36, "Free GPU: uploading photo and narration")
    try:
        with open(photo, "rb") as fi, open(wav16, "rb") as fa:
            r = httpx.post(f"{base}/jobs", headers=h, timeout=180,
                           data={"quality": settings.get("remote_lipsync_quality") or "hq"},
                           files={"image": (Path(photo).name, fi, _mime(photo)), "audio": ("narration.wav", fa, "audio/wav")})
    except httpx.ConnectError:
        raise RuntimeError("Free GPU server not reachable – is the Kaggle/Colab notebook still running? "
                           "Each restart gives a NEW link: paste it in Settings.")
    if r.status_code == 401:
        raise RuntimeError("Free GPU server rejected the token – copy the token printed by the notebook into Settings")
    r.raise_for_status()
    jid = r.json()["id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(5)
        try:
            s = httpx.get(f"{base}/jobs/{jid}", headers=h, timeout=30).json()
        except httpx.HTTPError:
            continue  # tunnels hiccup; keep polling
        st = s.get("status")
        progress(38, f"Free GPU: animating presenter ({st}, {int(time.time() - t0)} s{', ' + s['stage'] if s.get('stage') else ''})")
        if st == "done":
            with httpx.stream("GET", f"{base}/jobs/{jid}/video", headers=h, timeout=600) as resp:
                resp.raise_for_status()
                with open(out, "wb") as f:
                    for chunk in resp.iter_bytes():
                        f.write(chunk)
            return out
        if st == "error":
            err = str(s.get("error") or "")
            lines = [ln.strip() for ln in err.splitlines() if ln.strip()]
            key = next((ln for ln in reversed(lines) if "Error" in ln or "error" in ln), lines[-1] if lines else "unknown")
            raise RuntimeError(f"Free GPU server: {key[:300]}  ·  details: {err[-400:]}")
    raise TimeoutError("Free GPU server took too long")


# ------------------------------------------------------------------ local open-source model
def local_talk(photo, wav, out, progress, timeout=7200):
    tmpl = settings.get("local_presenter_cmd")
    outdir = Path(out).parent / "local_out"
    outdir.mkdir(exist_ok=True)
    vals = {"image": str(Path(photo).resolve()), "audio": str(Path(wav).resolve()),
            "out": str(Path(out).resolve()), "outdir": str(outdir.resolve())}
    cmd = tmpl
    for k, v in vals.items():
        cmd = cmd.replace("{" + k + "}", f'"{v}"' if os.name == "nt" else shlex.quote(v))
    progress(36, "Local model: animating presenter (this can take a while)")
    cwd = settings.get("local_presenter_cwd") or None
    r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError("Local presenter command failed: " + (r.stderr or r.stdout)[-600:])
    if Path(out).exists():
        return out
    vids = sorted(glob.glob(str(outdir / "**" / "*.mp4"), recursive=True), key=os.path.getmtime)
    if not vids:
        raise RuntimeError("Local presenter command produced no .mp4 (write to {out} or into {outdir})")
    return vids[-1]


# ------------------------------------------------------------------ stock photos
def pexels_image(query, out_path):
    key = settings.get("pexels_api_key")
    if not key or not query:
        return None
    r = httpx.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                  params={"query": query, "per_page": 1, "orientation": "landscape"}, timeout=20)
    r.raise_for_status()
    photos = r.json().get("photos") or []
    if not photos:
        return None
    img = httpx.get(photos[0]["src"]["large"], timeout=60, follow_redirects=True)
    img.raise_for_status()
    Path(out_path).write_bytes(img.content)
    return out_path
