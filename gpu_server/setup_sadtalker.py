"""Downloads SadTalker + weights and patches it for current Python / NumPy / Pillow / torchvision.
Run once per notebook session:  python setup_sadtalker.py  (from the folder you want SadTalker in)."""
import importlib.util
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path("SadTalker")

CHECKPOINTS = [
    "https://github.com/OpenTalker/SadTalker/releases/download/v0.0.2-rc/mapping_00109-model.pth.tar",
    "https://github.com/OpenTalker/SadTalker/releases/download/v0.0.2-rc/mapping_00229-model.pth.tar",
    "https://github.com/OpenTalker/SadTalker/releases/download/v0.0.2-rc/SadTalker_V0.0.2_256.safetensors",
]
GFPGAN = [
    "https://github.com/xinntao/facexlib/releases/download/v0.1.0/alignment_WFLW_4HG.pth",
    "https://github.com/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth",
    "https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth",
    "https://github.com/xinntao/facexlib/releases/download/v0.2.2/parsing_parsenet.pth",
]
# No old pins: works on the Python / NumPy 2 that Kaggle and Colab ship today (tested on Python 3.13).
PIP = ["face_alignment>=1.4.1", "imageio>=2.34", "imageio-ffmpeg", "librosa>=0.10.2", "resampy", "pydub",
       "kornia>=0.7.3", "yacs", "scikit-image", "facexlib==0.3.0", "gfpgan==1.3.8", "av", "safetensors",
       "fastapi", "uvicorn", "python-multipart"]


def sh(cmd):
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def fetch(url, folder):
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / url.rsplit("/", 1)[1]
    if out.exists() and out.stat().st_size > 1_000_000:
        return
    print("downloading", out.name, flush=True)
    urllib.request.urlretrieve(url, out)


def patch(rel, old, new):
    p = ROOT / rel
    s = p.read_text()
    if old in s:
        p.write_text(s.replace(old, new))
        print("patched", rel)


def install_basicsr():
    """basicsr 1.4.2 (needed by GFPGAN) can't be built on Python 3.12+ as published, and it imports a
    torchvision module that no longer exists. Download its source from PyPI, fix both, install it."""
    try:
        import basicsr  # noqa: F401
        return
    except Exception:
        pass
    import json
    import tarfile
    meta = json.load(urllib.request.urlopen("https://pypi.org/pypi/basicsr/1.4.2/json"))
    url = next(u["url"] for u in meta["urls"] if u["packagetype"] == "sdist")
    urllib.request.urlretrieve(url, "basicsr-1.4.2.tar.gz")
    with tarfile.open("basicsr-1.4.2.tar.gz") as t:
        t.extractall(".")
    src = Path("basicsr-1.4.2")
    setup = src / "setup.py"
    s = setup.read_text()
    s = s.replace("""        exec(compile(f.read(), version_file, 'exec'))
    return locals()['__version__']""", """        ns = {}
        exec(compile(f.read(), version_file, 'exec'), ns)
    return ns['__version__']""")
    setup.write_text(s)
    deg = src / "basicsr" / "data" / "degradations.py"
    deg.write_text(deg.read_text().replace("torchvision.transforms.functional_tensor", "torchvision.transforms.functional"))
    sh([sys.executable, "-m", "pip", "install", "-q", str(src.resolve())])


def main():
    if not ROOT.exists():
        sh(["git", "clone", "--depth", "1", "https://github.com/OpenTalker/SadTalker.git", str(ROOT)])
    install_basicsr()
    sh([sys.executable, "-m", "pip", "install", "-q", *PIP])

    for u in CHECKPOINTS:
        fetch(u, ROOT / "checkpoints")
    for u in GFPGAN:
        fetch(u, ROOT / "gfpgan" / "weights")

    # --- compatibility patches -------------------------------------------------
    # NumPy >= 1.24 removed np.float
    patch("src/face3d/util/my_awing_arch.py", "np.float, copy", "np.float64, copy")
    # NumPy >= 1.24 refuses ragged arrays here (t is a 2x1 array)
    patch("src/face3d/util/preprocess.py", "trans_params = np.array([w0, h0, s, t[0], t[1]])",
          "trans_params = np.array([w0, h0, float(np.ravel(s)[0]), float(np.ravel(t[0])[0]), float(np.ravel(t[1])[0])])")
    # Pillow >= 10 removed Image.ANTIALIAS
    patch("src/utils/croper.py", "Image.ANTIALIAS", "Image.LANCZOS")
    # torchvision >= 0.17 removed functional_tensor (used by basicsr, which GFPGAN imports)
    spec = importlib.util.find_spec("basicsr")
    if spec:
        deg = Path(spec.submodule_search_locations[0]) / "data" / "degradations.py"
        s = deg.read_text()
        if "functional_tensor" in s:
            deg.write_text(s.replace("torchvision.transforms.functional_tensor", "torchvision.transforms.functional"))
            print("patched basicsr degradations.py")
    print("SadTalker ready in", ROOT.resolve())


if __name__ == "__main__":
    main()
