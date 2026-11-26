"""Paths and constants for AvatarCast Studio."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("AVATARCAST_DATA", BASE_DIR / "data"))
MEDIA_DIR = DATA_DIR / "media"          # rendered videos, srt, thumbnails
UPLOAD_DIR = DATA_DIR / "uploads"       # logos, images, music, presenter photos
WORK_DIR = DATA_DIR / "work"            # temp audio etc.
DB_PATH = DATA_DIR / "avatarcast.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
DEFAULT_PRESENTER_PHOTO = ASSETS_DIR / "presenter_saree.jpg"

for d in (DATA_DIR, MEDIA_DIR, UPLOAD_DIR, WORK_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Video
WIDTH, HEIGHT, FPS = 1280, 720, 25
INTRO_SEC = 3.0
OUTRO_SEC = 3.0
SEGMENT_GAP_SEC = 0.45

DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"

FORMATS = {
    "news_bulletin": "News bulletin",
    "documentary": "Documentary / feature",
    "explainer": "Explainer",
    "announcement": "Public service announcement",
}

# language code -> display, edge-tts voices, gTTS code, espeak voice, words-per-second estimate
LANGUAGES = {
    "en": {"name": "English (India)", "edge": {"female": "en-IN-NeerjaNeural", "male": "en-IN-PrabhatNeural"}, "gtts": "en", "espeak": "en", "wps": 2.5},
    "hi": {"name": "Hindi", "edge": {"female": "hi-IN-SwaraNeural", "male": "hi-IN-MadhurNeural"}, "gtts": "hi", "espeak": "hi", "wps": 2.3},
    "or": {"name": "Odia", "edge": {"female": "or-IN-SubhasiniNeural", "male": "or-IN-SukantNeural"}, "gtts": None, "espeak": "or", "wps": 2.0},
    "bn": {"name": "Bengali", "edge": {"female": "bn-IN-TanishaaNeural", "male": "bn-IN-BashkarNeural"}, "gtts": "bn", "espeak": "bn", "wps": 2.1},
    "ta": {"name": "Tamil", "edge": {"female": "ta-IN-PallaviNeural", "male": "ta-IN-ValluvarNeural"}, "gtts": "ta", "espeak": "ta", "wps": 1.9},
    "te": {"name": "Telugu", "edge": {"female": "te-IN-ShrutiNeural", "male": "te-IN-MohanNeural"}, "gtts": "te", "espeak": "te", "wps": 2.0},
    "mr": {"name": "Marathi", "edge": {"female": "mr-IN-AarohiNeural", "male": "mr-IN-ManoharNeural"}, "gtts": "mr", "espeak": "mr", "wps": 2.1},
}

AVATAR_PRESETS = {
    "realistic": {"name": "Realistic presenter (photo)", "gender": "female"},
    "anchor_f": {"name": "Illustrated – Female", "gender": "female"},
    "anchor_m": {"name": "Illustrated – Male", "gender": "male"},
}
SKIN_TONES = {"wheat": (224, 172, 128), "brown": (176, 122, 84), "deep": (128, 84, 56), "fair": (238, 196, 160)}
OUTFITS = {"navy": (28, 44, 92), "maroon": (110, 24, 40), "charcoal": (48, 52, 60), "teal": (12, 96, 104), "saffron": (214, 110, 30)}
