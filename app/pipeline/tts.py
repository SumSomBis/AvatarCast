"""Text-to-speech with automatic fallback.

Order (engine=auto):
  Azure Speech (needs free key; has ALL Indian voices incl. Odia) ->
  Sarvam AI Bulbul (needs key; Indian TTS incl. Odia) ->
  Microsoft Edge neural voices (free, no key; NO Odia) ->
  Google gTTS (free; no Odia) -> eSpeak NG (offline, robotic) -> pyttsx3 (offline OS voice).
Voices are looked up from the service's live voice list, so renamed/retired voices don't break anything.
All engines end up as 24 kHz mono 16-bit WAV.
"""
import asyncio
import base64
import ctypes
import os
import re
import subprocess
import threading
import time
import wave
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from ..config import LANGUAGES

SR = 24000
LOCALE = {"en": "en-IN", "hi": "hi-IN", "or": "or-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN", "mr": "mr-IN"}
SARVAM_LANG = {"en": "en-IN", "hi": "hi-IN", "or": "od-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN", "mr": "mr-IN"}
SARVAM_SPEAKER = {"female": "priya", "male": "rahul"}
AZURE_HOST = os.environ.get("AZURE_TTS_HOST")  # tests only
SARVAM_URL = os.environ.get("SARVAM_TTS_URL", "https://api.sarvam.ai/text-to-speech")


class NotConfigured(Exception):
    """Engine needs a key that isn't set – skipped silently."""


def _setting(key):
    from .. import settings
    return (settings.get(key) or "").strip()


def _to_wav(src, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(SR),
                    "-sample_fmt", "s16", str(dst)], check=True)


def pick_voice(voices, lang, gender, preferred=None):
    """Choose a voice from a live list: [{'ShortName', 'Locale', 'Gender'}, …]."""
    loc = LOCALE.get(lang, "en-IN")
    cands = [v for v in voices if v.get("Locale", "").lower() == loc.lower()]
    if not cands:
        return None
    names = [v["ShortName"] for v in cands]
    if preferred in names:
        return preferred
    same = [v for v in cands if v.get("Gender", "").lower() == gender]
    pool = same or cands
    pool.sort(key=lambda v: ("Multilingual" in v["ShortName"], "Expressive" in v["ShortName"], v["ShortName"]))
    return pool[0]["ShortName"]


# ---------------------------------------------------------------- Microsoft Edge (free, no key)
_edge_voices = {"list": None, "t": 0}


def _edge_voice_list():
    import edge_tts
    if _edge_voices["list"] is None or time.time() - _edge_voices["t"] > 86400:
        _edge_voices["list"] = asyncio.run(edge_tts.list_voices())
        _edge_voices["t"] = time.time()
    return _edge_voices["list"]


def _edge(text, lang, gender, out_wav, rate):
    import edge_tts
    try:
        voice = pick_voice(_edge_voice_list(), lang, gender, LANGUAGES[lang]["edge"][gender])
    except Exception:
        voice = LANGUAGES[lang]["edge"][gender] if lang != "or" else None  # list unavailable: use the known name
    if not voice:
        raise RuntimeError(f"Microsoft's free Edge voices have no {LANGUAGES[lang]['name']} voice – "
                           "add a free Azure Speech or Sarvam key in Settings")
    mp3 = Path(out_wav).with_suffix(".mp3")
    pct = int(round((rate - 1.0) * 100))

    async def run():
        await edge_tts.Communicate(text, voice, rate=f"{pct:+d}%").save(str(mp3))

    asyncio.run(run())
    _to_wav(mp3, out_wav)
    mp3.unlink(missing_ok=True)


# ---------------------------------------------------------------- Azure Speech (free F0 tier, key + region)
_azure_voices = {}


def _azure_base():
    key, region = _setting("azure_speech_key"), _setting("azure_speech_region")
    if not key or not region:
        raise NotConfigured
    return (AZURE_HOST or f"https://{region}.tts.speech.microsoft.com"), key


def _azure(text, lang, gender, out_wav, rate):
    import httpx
    base, key = _azure_base()
    hdr = {"Ocp-Apim-Subscription-Key": key, "User-Agent": "AvatarCast"}
    if base not in _azure_voices:
        r = httpx.get(f"{base}/cognitiveservices/voices/list", headers=hdr, timeout=30)
        r.raise_for_status()
        _azure_voices[base] = r.json()
    voice = pick_voice(_azure_voices[base], lang, gender, LANGUAGES[lang]["edge"][gender])
    if not voice:
        raise RuntimeError(f"Azure has no {LANGUAGES[lang]['name']} voice in this region")
    pct = int(round((rate - 1.0) * 100))
    ssml = (f"<speak version='1.0' xml:lang='{LOCALE[lang]}'><voice name='{voice}'>"
            f"<prosody rate='{pct:+d}%'>{escape(text)}</prosody></voice></speak>")
    for attempt in range(4):
        r = httpx.post(f"{base}/cognitiveservices/v1", content=ssml.encode("utf-8"), timeout=120,
                       headers={**hdr, "Content-Type": "application/ssml+xml",
                                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"})
        if r.status_code != 429:
            break
        time.sleep(int(r.headers.get("Retry-After", 2 ** attempt)))  # free tier: 20 requests/minute
    if r.status_code >= 400:
        raise RuntimeError(f"Azure HTTP {r.status_code}: {r.text[:200]}")
    tmp = Path(out_wav).with_suffix(".az.wav")
    tmp.write_bytes(r.content)
    _to_wav(tmp, out_wav)
    tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- Sarvam AI Bulbul (Indian TTS, key)
def _chunks(text, limit=2400):
    parts, cur = [], ""
    for sent in re.split(r"(?<=[.!?।])\s+", text):
        if len(cur) + len(sent) + 1 > limit and cur:
            parts.append(cur)
            cur = sent
        else:
            cur = (cur + " " + sent).strip()
    if cur:
        parts.append(cur)
    return parts or [text[:limit]]


def _sarvam(text, lang, gender, out_wav, rate):
    import httpx
    key = _setting("sarvam_api_key")
    if not key:
        raise NotConfigured
    speaker = _setting("sarvam_speaker") or SARVAM_SPEAKER[gender]
    pcm_all = []
    for part in _chunks(text):
        r = httpx.post(SARVAM_URL, headers={"api-subscription-key": key}, timeout=120, json={
            "text": part, "language_code": SARVAM_LANG.get(lang, "en-IN"), "speaker": speaker,
            "model": _setting("sarvam_model") or "bulbul:v3", "pace": max(0.5, min(2.0, rate)),
            "speech_sample_rate": SR, "output_audio_codec": "wav"})
        if r.status_code >= 400:
            raise RuntimeError(f"Sarvam HTTP {r.status_code}: {r.text[:200]}")
        tmp = Path(out_wav).with_suffix(f".sv{len(pcm_all)}.wav")
        tmp.write_bytes(base64.b64decode(r.json()["audios"][0]))
        norm = tmp.with_suffix(".n.wav")
        _to_wav(tmp, norm)
        pcm_all.append(read_wav(norm)[0])
        tmp.unlink(missing_ok=True)
        norm.unlink(missing_ok=True)
    write_wav(out_wav, np.concatenate(pcm_all))


def _gtts(text, lang, gender, out_wav, rate):
    from gtts import gTTS
    code = LANGUAGES[lang]["gtts"]
    if not code:
        raise RuntimeError(f"gTTS has no voice for {lang}")
    mp3 = Path(out_wav).with_suffix(".mp3")
    gTTS(text, lang=code, tld="co.in").save(str(mp3))
    tmp = Path(out_wav).with_suffix(".raw.wav")
    _to_wav(mp3, tmp)
    # gTTS speed is fixed; adjust tempo with ffmpeg
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-filter:a", f"atempo={max(0.6, min(1.6, rate * 1.1)):.2f}",
                    str(out_wav)], check=True)
    mp3.unlink(missing_ok=True)
    tmp.unlink(missing_ok=True)


# ---- eSpeak NG via ctypes (offline; library shipped by the espeakng-loader wheel) ----
_esp = {"lib": None, "sr": 22050, "buf": [], "lock": threading.Lock()}


def _espeak_init():
    if _esp["lib"]:
        return
    import espeakng_loader
    lib = ctypes.CDLL(espeakng_loader.get_library_path())
    data = Path(espeakng_loader.get_data_path())
    lib.espeak_Initialize.restype = ctypes.c_int
    sr = -1
    for p in (str(data.parent), str(data)):
        sr = lib.espeak_Initialize(1, 0, p.encode(), 0)  # AUDIO_OUTPUT_RETRIEVAL
        if sr > 0:
            break
    if sr <= 0:
        raise RuntimeError("eSpeak NG failed to initialise")
    CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_short), ctypes.c_int, ctypes.c_void_p)

    def cb(wav, n, events):
        if n > 0 and wav:
            _esp["buf"].append(np.ctypeslib.as_array(wav, shape=(n,)).copy())
        return 0

    _esp["cb"] = CB(cb)  # keep reference alive
    lib.espeak_SetSynthCallback(_esp["cb"])
    _esp["lib"], _esp["sr"] = lib, sr


def _espeak(text, lang, gender, out_wav, rate):
    with _esp["lock"]:
        _espeak_init()
        lib = _esp["lib"]
        voice = LANGUAGES[lang]["espeak"] + ("+f3" if gender == "female" else "+m3")
        if lib.espeak_SetVoiceByName(voice.encode()) != 0:
            lib.espeak_SetVoiceByName(LANGUAGES[lang]["espeak"].encode())
        lib.espeak_SetParameter(1, int(165 * rate), 0)  # espeakRATE (words/min)
        _esp["buf"] = []
        b = text.encode("utf-8")
        lib.espeak_Synth(b, len(b) + 1, 0, 0, 0, 1, None, None)  # espeakCHARS_UTF8
        lib.espeak_Synchronize()
        pcm = np.concatenate(_esp["buf"]) if _esp["buf"] else np.zeros(1000, np.int16)
        sr = _esp["sr"]
    tmp = Path(out_wav).with_suffix(".es.wav")
    _write_wav(tmp, pcm.astype(np.int16), sr)
    _to_wav(tmp, out_wav)
    tmp.unlink(missing_ok=True)


def _pyttsx3(text, lang, gender, out_wav, rate):
    import pyttsx3
    eng = pyttsx3.init()
    eng.setProperty("rate", int(170 * rate))
    for v in eng.getProperty("voices"):
        if gender == "female" and ("female" in (v.name or "").lower() or "zira" in (v.name or "").lower()):
            eng.setProperty("voice", v.id)
            break
    tmp = Path(out_wav).with_suffix(".py.wav")
    eng.save_to_file(text, str(tmp))
    eng.runAndWait()
    _to_wav(tmp, out_wav)
    tmp.unlink(missing_ok=True)


ENGINES = {"azure": _azure, "sarvam": _sarvam, "edge": _edge, "gtts": _gtts, "espeak": _espeak, "pyttsx3": _pyttsx3}
NATURAL = {"azure", "sarvam", "edge", "gtts"}


ROBOTIC = {"espeak", "pyttsx3"}
LAST_ERRORS = []   # why better engines were skipped on the most recent call (shown to the user)


def synthesize(text, lang, gender, out_wav, engine="auto", rate=1.0, allow_robotic=True):
    """Write speech to out_wav; returns the engine that worked."""
    lang = lang if lang in LANGUAGES else "en"
    order = list(ENGINES) if engine in ("auto", "", None) else [engine] + [e for e in ENGINES if e != engine]
    if not allow_robotic:
        order = [e for e in order if e not in ROBOTIC]
    errors = []
    for name in order:
        try:
            ENGINES[name](text, lang, gender, out_wav, rate)
            if Path(out_wav).exists() and Path(out_wav).stat().st_size > 2000:
                LAST_ERRORS[:] = errors
                return name
            errors.append(f"{name}: produced no audio")
        except NotConfigured:
            continue
        except Exception as e:  # try the next engine
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:160]}")
    LAST_ERRORS[:] = errors
    raise RuntimeError("No natural voice available – " + " | ".join(errors))


def _write_wav(path, pcm, sr=SR):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.astype(np.int16).tobytes())


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        if w.getnchannels() > 1:
            pcm = pcm.reshape(-1, w.getnchannels()).mean(axis=1).astype(np.int16)
    return pcm, sr


def write_wav(path, pcm, sr=SR):
    _write_wav(path, pcm, sr)


def mouth_levels(pcm, sr, fps, levels=5):
    """Per-video-frame mouth openness 0..levels from the audio loudness envelope."""
    hop = sr / fps
    n = int(np.ceil(len(pcm) / hop))
    x = pcm.astype(np.float32) / 32768.0
    rms = np.array([np.sqrt(np.mean(x[int(i * hop):int((i + 1) * hop)] ** 2) + 1e-12) for i in range(n)])
    if not len(rms):
        return np.zeros(0, int)
    ref = np.percentile(rms, 92) + 1e-6
    v = np.clip(rms / ref, 0, 1)
    v[v < 0.12] = 0
    # light smoothing so the mouth doesn't flicker
    v = np.convolve(v, [0.25, 0.5, 0.25], mode="same")
    return np.round(v * levels).astype(int)
