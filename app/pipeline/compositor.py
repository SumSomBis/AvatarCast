"""Assembles the broadcast video: studio set, presenter, story panel, lower third,
captions, ticker, intro/outro – streamed frame by frame into FFmpeg."""
import math
import random
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from ..config import FPS, HEIGHT, INTRO_SEC, OUTRO_SEC, SEGMENT_GAP_SEC, WIDTH
from . import tts
from .avatar import BODY_H, BODY_W, HEAD_POS, MOUTH_LEVELS, get_presenter
from .fonts import Draw, font, wrap

PANEL = (40, 108, 720, 491)     # story panel box (x0, y0, x1, y1)  -> 680 x 383
ANCHOR_XY = (735, 52)           # top-left of presenter body sprite
VIDEO_BOX = (762, 98, 1248, 518)   # realistic presenter window (video or photo)
LT_Y = 540                      # lower third top
TICKER_Y = 668


def hex_rgb(h, default=(200, 16, 46)):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return default


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# ---------------------------------------------------------------- static art
def studio_background(accent):
    w, h = WIDTH, HEIGHT
    top, bottom = (10, 18, 40), (22, 40, 82)
    grad = np.linspace(0, 1, h)[:, None]
    arr = (np.array(top) * (1 - grad) + np.array(bottom) * grad)[:, None, :].repeat(w, axis=1)
    im = Image.fromarray(arr.astype(np.uint8).reshape(h, w, 3), "RGB")
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    g = Draw(glow)
    rnd = random.Random(7)
    for i in range(7):  # light beams
        x = 640 + i * 110
        g.polygon([(x, 0), (x + 60, 0), (x - 260, h), (x - 330, h)], fill=mix((0, 0, 0), accent, 0.18))
    for _ in range(26):  # bokeh
        x, y, r = rnd.randint(0, w), rnd.randint(0, 480), rnd.randint(8, 34)
        g.ellipse((x - r, y - r, x + r, y + r), fill=mix((0, 0, 0), (120, 160, 255), rnd.uniform(0.1, 0.35)))
    glow = glow.filter(ImageFilter.GaussianBlur(18))
    im = Image.fromarray(np.clip(np.asarray(im, np.int16) + np.asarray(glow, np.int16), 0, 255).astype(np.uint8))
    return im


def draw_desk(accent, channel):
    desk = Image.new("RGBA", (560, 70), (0, 0, 0, 0))
    d = Draw(desk)
    d.polygon([(20, 0), (540, 0), (560, 70), (0, 70)], fill=(232, 236, 244, 255))
    d.rectangle((0, 18, 560, 30), fill=(*accent, 255))
    f = font(22, True, channel)
    d.text((280, 50), channel.upper(), font=f, fill=(20, 30, 60), anchor="mm")
    return desk


def fit_cover(img, w, h):
    return ImageOps.fit(img.convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.45))


def rounded_mask(w, h, r):
    m = Image.new("L", (w, h), 0)
    Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=255)
    return m


class Ticker:
    def __init__(self, items, accent, label):
        self.h = 44
        f = font(24, False, " ".join(items))
        probe = Draw(Image.new("RGB", (1, 1)))
        gap = 64  # space for the dot separator (drawn, so it works in every font)
        widths = [int(probe.textlength(t, font=f)) for t in items]
        tw = sum(widths) + gap * len(items)
        self.strip = None
        if tw:
            reps = WIDTH // tw + 2  # enough copies to fill the view even for a short ticker
            self.strip = Image.new("RGB", (tw * reps, self.h), (14, 22, 46))
            d = Draw(self.strip)
            x = 0
            for _ in range(reps):
                for t, w in zip(items, widths):
                    d.text((x, self.h // 2), t, font=f, fill=(240, 240, 240), anchor="lm")
                    cx = x + w + gap // 2
                    d.ellipse((cx - 5, self.h // 2 - 5, cx + 5, self.h // 2 + 5), fill=accent)
                    x += w + gap
            self.tw = tw
        self.label_w = 190
        self.label = Image.new("RGB", (self.label_w, self.h), accent)
        Draw(self.label).text((self.label_w // 2, self.h // 2), label, font=font(21, True, label),
                                         fill=(255, 255, 255), anchor="mm")

    def paste(self, frame, t, speed=110):
        x0 = 40
        frame.paste(self.label, (x0, TICKER_Y))
        if self.strip is None:
            return
        view_w = WIDTH - 40 - (x0 + self.label_w)
        off = int(t * speed) % self.tw
        frame.paste(self.strip.crop((off, 0, off + view_w, self.h)), (x0 + self.label_w, TICKER_Y))


# ---------------------------------------------------------------- per-segment visuals
class StoryPanel:
    """Either an image with a slow Ken-Burns zoom, or animated key-point bullets."""

    def __init__(self, seg, accent, number, image_path=None):
        self.w, self.h = PANEL[2] - PANEL[0], PANEL[3] - PANEL[1]
        self.mask = rounded_mask(self.w, self.h, 14)
        self.image = None
        if image_path and Path(image_path).exists():
            try:
                self.image = fit_cover(Image.open(image_path), int(self.w * 1.12), int(self.h * 1.12))
            except Exception:
                self.image = None
        self.cards = []
        if self.image is None:
            kps = seg.get("keypoints") or []
            self.cards = [self._card(seg, accent, number, kps[:n], len(kps)) for n in range(len(kps) + 1)]
            self.n_kp = len(kps)

    def _card(self, seg, accent, number, shown, total):
        w, h = self.w, self.h
        im = Image.new("RGB", (w, h), (246, 247, 250))
        d = Draw(im)
        d.rectangle((0, 0, w, 8), fill=accent)
        d.rectangle((0, 8, 12, h), fill=mix(accent, (255, 255, 255), 0.75))
        heading = seg.get("heading") or ""
        fh = font(36 if total else 46, True, heading)
        lines = wrap(d, heading, fh, w - 80)[:3]
        y = 34 if total else (h - len(lines) * (fh.size + 10)) // 2
        for ln in lines:
            d.text((40, y), ln, font=fh, fill=(14, 24, 52))
            y += fh.size + 10
        if total:
            d.line((40, y + 8, 160, y + 8), fill=accent, width=4)
            y += 30
            for kp in shown:
                fk = font(27, False, kp)
                kl = wrap(d, kp, fk, w - 110)[:2]
                d.rounded_rectangle((40, y + 8, 56, y + 24), radius=3, fill=accent)
                for ln in kl:
                    d.text((72, y), ln, font=fk, fill=(36, 44, 64))
                    y += fk.size + 8
                y += 10
        return im

    def frame(self, t, dur):
        if self.image is not None:
            p = min(1.0, t / max(dur, 0.1))
            z = 1.0 + 0.10 * p
            iw, ih = self.image.size
            cw, ch = iw / z, ih / z
            cx, cy = iw / 2 + (p - 0.5) * 18, ih / 2
            im = self.image.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2)))
            return im.resize((self.w, self.h), Image.BILINEAR)
        if not self.n_kp:
            return self.cards[0]
        shown = min(self.n_kp, 1 + int((t / max(dur * 0.75, 0.1)) * self.n_kp))
        return self.cards[shown]


class VideoReader:
    """Streams frames of an external presenter video (e.g. D-ID) sized to a box."""

    def __init__(self, path, w, h):
        self.w, self.h, self.last = w, h, None
        self.p = subprocess.Popen(
            ["ffmpeg", "-loglevel", "error", "-i", str(path), "-vf",
             f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-{w})/2:(ih-{h})*0.25",
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)

    def next(self):
        buf = self.p.stdout.read(self.w * self.h * 3) if self.p else b""
        if len(buf) == self.w * self.h * 3:
            self.last = Image.frombytes("RGB", (self.w, self.h), buf)
        return self.last

    def close(self):
        if self.p:
            self.p.kill()
            self.p = None


class StillPresenter:
    """Fallback when no talking-head engine is configured: the photo with a slow push-in."""

    def __init__(self, path, w, h):
        img = Image.open(path).convert("RGB")
        self.base = ImageOps.fit(img, (int(w * 1.08), int(h * 1.08)), Image.LANCZOS, centering=(0.5, 0.3))
        self.w, self.h = w, h

    def frame(self, t):
        z = 1.0 + 0.03 * (0.5 + 0.5 * math.sin(t / 6.0))
        iw, ih = self.base.size
        cw, ch = iw / z / 1.08 * 1.0, ih / z / 1.08
        x0, y0 = (iw - cw) / 2, (ih - ch) * 0.35
        return self.base.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((self.w, self.h), Image.BILINEAR)


def caption_chunks(text, d, f, max_w=1150):
    words, chunks, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > max_w and cur:
            chunks.append(cur)
            cur = w
        else:
            cur = t
        if cur.endswith((".", "?", "!", "।")) and len(cur) > 40:
            chunks.append(cur)
            cur = ""
    if cur:
        chunks.append(cur)
    return chunks


def srt_time(s):
    ms = int(round(s * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


# ---------------------------------------------------------------- main render
def render(script, brief, seg_media, out_dir, progress=lambda p, m="": None, make_presenter=None):
    """
    seg_media: list (one per segment) of {"wav": path, "image": optional panel image path}
    make_presenter: optional callback(body_wav_path) -> talking-head video path (or None). The body audio
        runs from the first word to the end of the last segment, so the video maps 1:1 onto the timeline.
    brief["avatar"] == "realistic" uses brief["presenter_photo"]; otherwise the illustrated anchor is drawn.
    Returns dict(video, srt, thumb, duration, presenter_mode).
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = hex_rgb(brief.get("channel_color") or "#c8102e")
    channel = brief.get("channel_name") or "AvatarCast News"
    title = script.get("title") or brief.get("title") or ""
    segs = script["segments"]
    lang_text = " ".join(s["narration"] for s in segs)

    # ---------- audio timeline
    sr = tts.SR
    parts = [np.zeros(int(INTRO_SEC * sr), np.int16)]
    timeline, cursor = [], INTRO_SEC
    for seg, media in zip(segs, seg_media):
        pcm, psr = tts.read_wav(media["wav"])
        if psr != sr:
            raise RuntimeError("unexpected sample rate")
        dur = len(pcm) / sr
        timeline.append({"start": cursor, "dur": dur, "mouth": tts.mouth_levels(pcm, sr, FPS, MOUTH_LEVELS)})
        parts += [pcm, np.zeros(int(SEGMENT_GAP_SEC * sr), np.int16)]
        cursor += dur + SEGMENT_GAP_SEC
    body_end = cursor
    parts.append(np.zeros(int(OUTRO_SEC * sr), np.int16))
    total = body_end + OUTRO_SEC
    master = out_dir / "master.wav"
    master_pcm = np.concatenate(parts)
    tts.write_wav(master, master_pcm, sr)
    n_frames = int(math.ceil(total * FPS))

    # ---------- realistic presenter
    realistic = brief.get("avatar") == "realistic"
    vbox = (VIDEO_BOX[2] - VIDEO_BOX[0], VIDEO_BOX[3] - VIDEO_BOX[1])
    vmask = rounded_mask(*vbox, 16)
    reader = still = None
    presenter_mode = "illustrated"
    if realistic:
        pvid = None
        if make_presenter:
            body_wav = out_dir / "body.wav"
            tts.write_wav(body_wav, master_pcm[int(INTRO_SEC * sr):int(body_end * sr)], sr)
            pvid = make_presenter(body_wav)
            body_wav.unlink(missing_ok=True)
        if pvid:
            reader = VideoReader(pvid, *vbox)
            presenter_mode = "talking"
        else:
            still = StillPresenter(brief["presenter_photo"], *vbox)
            presenter_mode = "still"

    # ---------- static assets
    progress(32, "Building studio set")
    presenter = get_presenter(brief.get("avatar", "anchor_f"), brief.get("skin", "wheat"), brief.get("outfit", "navy"))
    bg = studio_background(accent)
    desk = draw_desk(accent, channel)
    body = presenter.body.crop((0, 0, BODY_W, min(BODY_H, LT_Y - ANCHOR_XY[1])))  # hidden below the desk
    logo = None
    if brief.get("logo_path") and Path(brief["logo_path"]).exists():
        try:
            logo = Image.open(brief["logo_path"]).convert("RGBA")
            logo.thumbnail((140, 58))
        except Exception:
            logo = None
    date_str = datetime.now().strftime("%d %b %Y").upper()
    disclosure = str(brief.get("ai_disclosure", "1")) == "1"

    base = bg.copy()
    d = Draw(base)
    # back-wall screen behind the presenter
    d.rounded_rectangle((760, 96, 1250, 520), radius=18, fill=(16, 30, 64), outline=(60, 90, 150), width=2)
    for y in range(110, 510, 22):
        d.line((775, y, 1235, y), fill=(22, 40, 80), width=1)
    # channel bug
    x = 40
    if logo:
        base.paste(logo, (x, 26 + (58 - logo.height) // 2), logo)
        x += logo.width + 12
    fc = font(26, True, channel)
    cw = int(d.textlength(channel, font=fc)) + 36
    d.rounded_rectangle((x, 34, x + cw, 78), radius=6, fill=accent)
    d.text((x + cw / 2, 56), channel, font=fc, fill=(255, 255, 255), anchor="mm")
    fd = font(20, True)
    d.text((WIDTH - 40, 46), date_str, font=fd, fill=(220, 228, 245), anchor="rm")
    if disclosure:
        lbl = "AI-GENERATED PRESENTER"
        fl = font(14, True)
        lw = int(d.textlength(lbl, font=fl)) + 20
        d.rounded_rectangle((WIDTH - 40 - lw, 64, WIDTH - 40, 86), radius=4, outline=(200, 210, 235), width=1)
        d.text((WIDTH - 40 - lw / 2, 75), lbl, font=fl, fill=(200, 210, 235), anchor="mm")
    # panel frame + lower-third backgrounds
    d.rounded_rectangle((PANEL[0] - 4, PANEL[1] - 4, PANEL[2] + 4, PANEL[3] + 4), radius=16, fill=(255, 255, 255))
    d.rectangle((40, LT_Y + 48, WIDTH - 40, LT_Y + 98), fill=(246, 247, 250))
    d.rectangle((40, LT_Y, WIDTH - 40, LT_Y + 48), fill=(14, 22, 46))

    ticker_items = [t for t in (brief.get("ticker_override") or script.get("ticker") or []) if t]
    ticker = Ticker(ticker_items, accent, brief.get("ticker_label") or "HEADLINES")

    tag = (brief.get("tag") or {"news_bulletin": "NEWS", "documentary": "FEATURE", "explainer": "EXPLAINER",
                                "announcement": "NOTICE"}.get(brief.get("format"), "NEWS"))
    ft = font(22, True, tag)

    # per-segment caches
    panels, headings, caps = [], [], []
    probe = Draw(Image.new("RGB", (1, 1)))
    fcap = font(26, False, lang_text)
    srt_lines, srt_i = [], 1
    for i, (seg, media, tl) in enumerate(zip(segs, seg_media, timeline)):
        panels.append(StoryPanel(seg, accent, i + 1, media.get("image")))
        hd = seg.get("heading") or ""
        fh = font(26, True, hd)
        tag_w = int(probe.textlength(tag, font=ft)) + 34
        him = Image.new("RGB", (WIDTH - 80, 48), (14, 22, 46))
        hdr = Draw(him)
        hdr.rectangle((0, 0, tag_w, 48), fill=accent)
        hdr.text((tag_w / 2, 24), tag, font=ft, fill=(255, 255, 255), anchor="mm")
        hl = wrap(hdr, hd, fh, WIDTH - 80 - tag_w - 40)
        hdr.text((tag_w + 20, 24), hl[0] if hl else "", font=fh, fill=(255, 255, 255), anchor="lm")
        headings.append((him, tag_w))
        # captions timed by character share
        chunks = caption_chunks(seg["narration"], probe, fcap)
        weights = np.array([max(1, len(c)) for c in chunks], float)
        bounds = np.concatenate([[0], np.cumsum(weights) / weights.sum()]) * tl["dur"]
        cl = []
        for c, a, b in zip(chunks, bounds[:-1], bounds[1:]):
            cim = Image.new("RGB", (WIDTH - 80, 50), (246, 247, 250))
            Draw(cim).text((20, 25), c, font=fcap, fill=(18, 24, 40), anchor="lm")
            cl.append((a, b, cim))
            srt_lines.append(f"{srt_i}\n{srt_time(tl['start'] + a)} --> {srt_time(tl['start'] + b)}\n{c}\n")
            srt_i += 1
        caps.append(cl)

    # intro / outro cards
    def title_card(big, small, p):
        im = bg.copy()
        dd = Draw(im)
        bar = int(min(1, p * 2.2) * WIDTH)
        dd.rectangle((0, 300, bar, 420), fill=accent)
        fb = font(64, True, big)
        dd.text((WIDTH // 2, 360), big, font=fb, fill=(255, 255, 255), anchor="mm")
        if small:
            fs = font(32, False, small)
            sl = wrap(dd, small, fs, WIDTH - 200)[:2]
            for k, ln in enumerate(sl):
                dd.text((WIDTH // 2, 460 + k * 44), ln, font=fs, fill=(225, 232, 248), anchor="mm")
        dd.text((WIDTH // 2, 560), date_str, font=fd, fill=(170, 185, 215), anchor="mm")
        if logo:
            im.paste(logo, ((WIDTH - logo.width) // 2, 200), logo)
        return im

    intro_frames = [title_card(channel, title, k / (INTRO_SEC * FPS)) for k in range(0, int(INTRO_SEC * FPS), 2)]
    outro_img = title_card(channel, brief.get("outro_text") or title, 1.0)

    # blink schedule
    rnd = random.Random(11)
    blinks, f = set(), rnd.randint(40, 90)
    while f < n_frames:
        blinks.update(range(f, f + 4))
        f += rnd.randint(70, 140)

    # ---------- encoder
    out_mp4 = out_dir / "video.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}",
           "-r", str(FPS), "-i", "-", "-i", str(master)]
    music = brief.get("music_path")
    if music and Path(music).exists():
        cmd += ["-stream_loop", "-1", "-i", str(music), "-filter_complex",
                f"[2:a]volume={float(brief.get('music_volume', 0.12)):.2f},afade=t=out:st={max(0, total - 2):.2f}:d=2[m];"
                "[1:a][m]amix=inputs=2:duration=first:normalize=0[a]", "-map", "0:v", "-map", "[a]"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out_mp4)]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

    seg_idx = 0
    thumb_saved = False
    try:
        for fi in range(n_frames):
            t = fi / FPS
            if t < INTRO_SEC:
                frame = intro_frames[min(len(intro_frames) - 1, fi // 2)]
            elif t >= body_end:
                frame = outro_img
            else:
                while seg_idx + 1 < len(segs) and t >= timeline[seg_idx + 1]["start"]:
                    seg_idx += 1
                tl, seg = timeline[seg_idx], segs[seg_idx]
                lt = t - tl["start"]  # local time (may be in the gap after speech)
                frame = base.copy()

                # presenter
                if reader or still:
                    vf = reader.next() if reader else still.frame(t)
                    if vf:
                        frame.paste(vf, VIDEO_BOX[:2], vmask)
                    frame.paste(desk, (ANCHOR_XY[0] - 20, 478), desk)
                else:
                    mf = int(lt * FPS)
                    mouth = int(tl["mouth"][mf]) if 0 <= mf < len(tl["mouth"]) else 0
                    blink = 1 if fi in blinks else 0
                    dy = 2.0 * math.sin(t * 2 * math.pi / 3.7) - (1.5 if mouth >= 3 else 0)
                    dx = 1.5 * math.sin(t * 2 * math.pi / 5.3)
                    frame.paste(body, ANCHOR_XY, body)
                    head = presenter.heads[(mouth, blink)]
                    frame.paste(head, (int(ANCHOR_XY[0] + HEAD_POS[0] + dx), int(ANCHOR_XY[1] + HEAD_POS[1] + dy)), head)
                    frame.paste(desk, (ANCHOR_XY[0] - 20, 470), desk)

                # story panel
                frame.paste(panels[seg_idx].frame(lt, tl["dur"]), PANEL[:2], panels[seg_idx].mask)

                # lower third with slide-in
                him, tag_w = headings[seg_idx]
                k = min(1.0, lt / 0.45)
                ease = 1 - (1 - k) ** 3
                vis = int(tag_w + (him.width - tag_w) * ease)
                frame.paste(him.crop((0, 0, vis, 48)), (40, LT_Y))
                for a, b, cim in caps[seg_idx]:
                    if a <= lt < b:
                        frame.paste(cim, (40, LT_Y + 48))
                        break
                ticker.paste(frame, t)

                if not thumb_saved and lt > 1.5:
                    frame.save(out_dir / "thumb.jpg", quality=85)
                    thumb_saved = True

            # fade in/out
            fade = min(1.0, fi / 8, (n_frames - 1 - fi) / 10)
            if fade < 1.0:
                frame = Image.eval(frame, lambda v, f=max(0.0, fade): int(v * f))

            enc.stdin.write(frame.tobytes())
            if fi % 50 == 0:
                progress(35 + int(60 * fi / n_frames), f"Rendering frame {fi}/{n_frames}")
    finally:
        if reader:
            reader.close()
        try:
            enc.stdin.close()
        except Exception:
            pass
        enc.wait()
    if enc.returncode != 0:
        raise RuntimeError("FFmpeg failed: " + enc.stderr.read().decode()[-400:])

    if not thumb_saved:
        outro_img.save(out_dir / "thumb.jpg", quality=85)
    (out_dir / "subtitles.srt").write_text("\n".join(srt_lines), encoding="utf-8")
    master.unlink(missing_ok=True)
    return {"video": out_mp4, "srt": out_dir / "subtitles.srt", "thumb": out_dir / "thumb.jpg", "duration": total,
            "presenter_mode": presenter_mode}
