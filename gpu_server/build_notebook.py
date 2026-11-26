"""Builds AvatarCast_Free_LipSync.ipynb (Kaggle / Colab) from the files in this folder.
Run:  python gpu_server/build_notebook.py"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip().splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip().splitlines(keepends=True)}


def writefile(name):
    return code(f"%%writefile {name}\n" + (HERE / name).read_text())


cells = [
    md("""
# AvatarCast – free lip-sync server (SadTalker on a free GPU)

Makes the presenter photo speak, for free, using Kaggle's (or Colab's) GPU.

**Kaggle:** right panel → *Session options* → **Accelerator: GPU T4** (or P100) and **Internet: On**
(Kaggle asks for phone verification once). Then **Run All**.
**Colab:** *Runtime → Change runtime type → T4 GPU*, then *Runtime → Run all*.

When the last cells finish you'll see a **LINK** and a **TOKEN**. Paste both into
AvatarCast → Settings → Realistic presenter → *Free GPU notebook*, click **Test**, then **Save settings**.

Keep this tab open while you make videos. Every new session prints a **new link**.
"""),
    code("""
# 1. Check the GPU
!nvidia-smi --query-gpu=name,memory.total --format=csv || echo "NO GPU – turn on the GPU accelerator first"
"""),
    writefile("setup_sadtalker.py"),
    writefile("run_sadtalker.py"),
    writefile("lipsync_server.py"),
    code("""
# 2. Install SadTalker + models (about 3-5 minutes the first time)
!python setup_sadtalker.py
"""),
    code("""
# 3. Start the server and a free public link (Cloudflare quick tunnel)
import os, re, secrets, stat, subprocess, sys, time, urllib.request

TOKEN = secrets.token_urlsafe(16)
env = dict(os.environ, LIPSYNC_TOKEN=TOKEN, SADTALKER_DIR=os.path.abspath("SadTalker"), LIPSYNC_PORT="7860")
subprocess.run("pkill -f '[l]ipsync_server.py'; pkill -f '[c]loudflared tunnel'", shell=True)  # stop old copies if re-run
time.sleep(1)
server = subprocess.Popen([sys.executable, "lipsync_server.py"], env=env,
                          stdout=open("server.log", "w"), stderr=subprocess.STDOUT)

# wait until the server answers (or show why it crashed)
for _ in range(60):
    time.sleep(1)
    if server.poll() is not None:
        print("SERVER CRASHED – last lines of server.log:\\n")
        print("".join(open("server.log").readlines()[-30:]))
        raise SystemExit("Fix the error above (or paste it to get help), then re-run this cell.")
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:7860/health", headers={"X-Token": TOKEN}), timeout=3)
        print("Server is up.")
        break
    except Exception:
        pass
else:
    print("Server did not answer in 60 s – see server.log")

if not os.path.exists("cloudflared"):
    urllib.request.urlretrieve("https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64", "cloudflared")
    os.chmod("cloudflared", os.stat("cloudflared").st_mode | stat.S_IEXEC)
tunnel = subprocess.Popen(["./cloudflared", "tunnel", "--url", "http://127.0.0.1:7860", "--no-autoupdate"],
                          stdout=open("tunnel.log", "w"), stderr=subprocess.STDOUT)

LINK = None
for _ in range(90):
    time.sleep(1)
    m = re.search(r"https://[a-z0-9-]+\\.trycloudflare\\.com", open("tunnel.log").read())
    if m:
        LINK = m.group(0)
        break

print("=" * 70)
print("LINK :", LINK or "not ready – re-run this cell (see tunnel.log)")
print("TOKEN:", TOKEN)
print("=" * 70)
print("Paste both into AvatarCast → Settings → Realistic presenter → Free GPU notebook")
"""),
    code("""
# 4. Self-test on the GPU with SadTalker's sample face and audio (about 1 minute)
import json, time, urllib.request, uuid
from IPython.display import Video, display

def post_job(img, aud, quality="fast"):
    b = uuid.uuid4().hex
    parts = []
    for name, path, ctype in (("image", img, "image/png"), ("audio", aud, "audio/wav")):
        parts.append(f'--{b}\\r\\nContent-Disposition: form-data; name="{name}"; filename="{os.path.basename(path)}"\\r\\n'
                     f'Content-Type: {ctype}\\r\\n\\r\\n'.encode() + open(path, "rb").read() + b"\\r\\n")
    parts.append(f'--{b}\\r\\nContent-Disposition: form-data; name="quality"\\r\\n\\r\\n{quality}\\r\\n--{b}--\\r\\n'.encode())
    req = urllib.request.Request("http://127.0.0.1:7860/jobs", data=b"".join(parts), method="POST",
                                 headers={"X-Token": TOKEN, "Content-Type": f"multipart/form-data; boundary={b}"})
    return json.load(urllib.request.urlopen(req))["id"]

def get(path):
    return urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:7860" + path, headers={"X-Token": TOKEN}))

if server.poll() is not None:
    print("".join(open("server.log").readlines()[-30:]))
    raise SystemExit("The server is not running – re-run cell 3 first.")
jid = post_job("SadTalker/examples/source_image/full_body_1.png", "SadTalker/examples/driven_audio/bus_chinese.wav")
while True:
    s = json.load(get(f"/jobs/{jid}"))
    print(s["status"], s["elapsed"], "s", s["stage"][:70], end="\\r")
    if s["status"] in ("done", "error"):
        break
    time.sleep(5)
print()
if s["status"] == "done":
    open("selftest.mp4", "wb").write(get(f"/jobs/{jid}/video").read())
    display(Video("selftest.mp4", embed=True, width=400))
    print("Self-test OK – the server works.")
else:
    print(s["error"])
"""),
    code("""
# 5. Keep-alive: leave this running while you make videos (stop it to end the session)
while True:
    try:
        h = json.load(get("/health"))
        print(time.strftime("%H:%M:%S"), "| LINK", LINK, "| queue", h["queue"], "| running", h["running"], end="\\r")
    except Exception as e:
        print("server problem:", e, "– see server.log")
    time.sleep(60)
"""),
]

nb = {"nbformat": 4, "nbformat_minor": 5, "cells": cells,
      "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                   "language_info": {"name": "python"},
                   "accelerator": "GPU",
                   "kaggle": {"accelerator": "gpu", "isInternetEnabled": True, "isGpuEnabled": True}}}
out = HERE.parent / "AvatarCast_Free_LipSync.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)
