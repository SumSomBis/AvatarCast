"""Settings: environment variables override values saved from the Settings page."""
import os

from . import db

KEYS = {
    "anthropic_api_key": "ANTHROPIC_API_KEY",
    "claude_model": "CLAUDE_MODEL",
    "script_writer": "SCRIPT_WRITER",            # auto | claude | gemini | groq
    "gemini_api_key": "GEMINI_API_KEY",
    "gemini_model": "GEMINI_MODEL",              # empty = pick the best free Flash model automatically
    "groq_api_key": "GROQ_API_KEY",
    "groq_model": "GROQ_MODEL",
    "remote_lipsync_url": "REMOTE_LIPSYNC_URL",  # free GPU server (Kaggle/Colab notebook)
    "remote_lipsync_token": "REMOTE_LIPSYNC_TOKEN",
    "remote_lipsync_quality": "REMOTE_LIPSYNC_QUALITY",  # fast | hq
    "did_api_key": "DID_API_KEY",
    "heygen_api_key": "HEYGEN_API_KEY",
    "heygen_avatar_id": "HEYGEN_AVATAR_ID",
    "presenter_engine": "PRESENTER_ENGINE",      # auto | heygen | did | local | none
    "presenter_photo": "PRESENTER_PHOTO",        # uploaded file name; empty = bundled saree presenter
    "local_presenter_cmd": "LOCAL_PRESENTER_CMD",
    "local_presenter_cwd": "LOCAL_PRESENTER_CWD",
    "pexels_api_key": "PEXELS_API_KEY",
    "tts_engine": "TTS_ENGINE",          # auto | azure | sarvam | edge | gtts | espeak | pyttsx3
    "azure_speech_key": "AZURE_SPEECH_KEY",
    "azure_speech_region": "AZURE_SPEECH_REGION",   # e.g. centralindia
    "sarvam_api_key": "SARVAM_API_KEY",
    "sarvam_speaker": "SARVAM_SPEAKER",
    "sarvam_model": "SARVAM_MODEL",
    "channel_name": "CHANNEL_NAME",
    "channel_color": "CHANNEL_COLOR",
    "channel_logo": "CHANNEL_LOGO",
    "ai_disclosure": "AI_DISCLOSURE",    # "1" shows an "AI-generated presenter" label
}

DEFAULTS = {
    "claude_model": "",
    "tts_engine": "auto",
    "presenter_engine": "auto",
    "script_writer": "auto",
    "remote_lipsync_quality": "hq",
    "channel_name": "AvatarCast News",
    "channel_color": "#c8102e",
    "channel_logo": "",
    "ai_disclosure": "1",
}

SECRET = {"anthropic_api_key", "gemini_api_key", "groq_api_key", "azure_speech_key", "sarvam_api_key", "did_api_key", "heygen_api_key", "pexels_api_key",
          "remote_lipsync_token"}


def get(key, default=None):
    env = KEYS.get(key)
    if env and os.environ.get(env):
        return os.environ[env]
    v = db.get_settings().get(key)
    if v not in (None, ""):
        return v
    return DEFAULTS.get(key, default)


def public():
    """Settings for the UI – secrets masked."""
    out = {}
    for k in KEYS:
        v = get(k, "")
        if k in SECRET:
            out[k] = ("••••" + v[-4:]) if v else ""
        else:
            out[k] = v
    return out


def save(values: dict):
    clean = {}
    for k, v in values.items():
        if k not in KEYS:
            continue
        if k in SECRET and isinstance(v, str) and v.startswith("••••"):
            continue  # unchanged masked value
        clean[k] = v
    db.set_settings(clean)
