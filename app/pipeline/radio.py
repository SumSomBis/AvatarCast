"""Radio bulletins: the voiced script as broadcast-ready audio – no presenter, no video.

Segments are joined with short pauses, background music (if any) is mixed in under the voice, and the result is
loudness-normalised to EBU R128 (-23 LUFS, the broadcast standard). Outputs: audio.mp3 (playout, web),
audio.wav (48 kHz, for the station's broadcast chain) and subtitles.srt (a timed transcript).
"""
import re
import subprocess
from pathlib import Path

import numpy as np

from . import tts
from .compositor import srt_time

LEAD_SEC = 1.0     # silence before the first word
GAP_SEC = 0.6      # pause between segments (a little longer than TV – no visuals to carry the change)
TAIL_SEC = 1.5     # silence after the sign-off
LOUDNESS = "loudnorm=I=-23:TP=-1.5:LRA=11"


def _cues(text, start, dur):
    """Split narration into sentences, timed by their share of the characters."""
    parts = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", text) if s.strip()] or [text]
    w = np.array([max(1, len(s)) for s in parts], float)
    bounds = np.concatenate([[0], np.cumsum(w) / w.sum()]) * dur
    return [(start + a, start + b, s) for s, a, b in zip(parts, bounds[:-1], bounds[1:])]


def _ffmpeg(args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("FFmpeg failed: " + r.stderr.strip()[-400:])


def render(script, brief, seg_wavs, out_dir, progress=lambda p, m="": None):
    """seg_wavs: one narration WAV per script segment. Returns dict(audio, wav, srt, duration)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sr = tts.SR
    parts, cues, cursor = [np.zeros(int(LEAD_SEC * sr), np.int16)], [], LEAD_SEC
    for seg, wav in zip(script["segments"], seg_wavs):
        pcm, psr = tts.read_wav(wav)
        if psr != sr:
            raise RuntimeError("unexpected sample rate")
        dur = len(pcm) / sr
        cues += _cues(seg["narration"], cursor, dur)
        parts += [pcm, np.zeros(int(GAP_SEC * sr), np.int16)]
        cursor += dur + GAP_SEC
    parts.append(np.zeros(int(TAIL_SEC * sr), np.int16))
    total = cursor + TAIL_SEC
    voice = out_dir / "voice.wav"
    tts.write_wav(voice, np.concatenate(parts), sr)

    progress(80, "Mixing and levelling the audio")
    wav = out_dir / "audio.wav"
    music = brief.get("music_path")
    if music and Path(music).exists():
        vol = float(brief.get("music_volume", 0.12))
        _ffmpeg(["-i", str(voice), "-stream_loop", "-1", "-i", str(music), "-filter_complex",
                 f"[1:a]volume={vol:.2f},afade=t=out:st={max(0, total - 2):.2f}:d=2[m];"
                 f"[0:a][m]amix=inputs=2:duration=first:normalize=0,{LOUDNESS}[a]",
                 "-map", "[a]", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", "-t", f"{total:.3f}", str(wav)])
    else:
        _ffmpeg(["-i", str(voice), "-af", LOUDNESS, "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)])
    voice.unlink(missing_ok=True)

    progress(92, "Encoding MP3")
    mp3 = out_dir / "audio.mp3"
    title = script.get("title") or brief.get("title") or ""
    _ffmpeg(["-i", str(wav), "-c:a", "libmp3lame", "-b:a", "128k", "-ar", "44100",
             "-metadata", f"title={title}", "-metadata", f"artist={brief.get('channel_name') or ''}", str(mp3)])

    srt = out_dir / "subtitles.srt"
    srt.write_text("\n".join(f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1)),
                   encoding="utf-8")
    return {"audio": mp3, "wav": wav, "srt": srt, "duration": total}
