"""Font selection with Indian-script coverage.

Search order: app/fonts (drop any .ttf/.otf here, e.g. Noto Sans Devanagari/Oriya),
then OS fonts (Windows Nirmala UI covers every Indian script), then common Linux/mac
fonts. The first font whose character map contains the text's script is used.
"""
import glob
import os
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont, features

APP_FONTS = Path(__file__).resolve().parent.parent / "fonts"
RAQM = features.check("raqm")

WIN = os.environ.get("WINDIR", "C:/Windows") + "/Fonts/"
CANDIDATES = {
    True: [  # bold
        WIN + "NirmalaB.ttf", WIN + "Nirmala.ttc", WIN + "segoeuib.ttf", WIN + "arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Unicode.ttf",
        "**/NotoSans*-Bold.ttf", "**/Poppins-Bold.ttf", "**/FreeSansBold.ttf", "**/FreeSerifBold.ttf",
        "**/DejaVuSans-Bold.ttf", "**/LiberationSans-Bold.ttf",
    ],
    False: [
        WIN + "Nirmala.ttf", WIN + "Nirmala.ttc", WIN + "segoeui.ttf", WIN + "arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial Unicode.ttf",
        "**/NotoSans*-Regular.ttf", "**/Poppins-Medium.ttf", "**/FreeSans.ttf", "**/FreeSerif.ttf",
        "**/DejaVuSans.ttf", "**/LiberationSans-Regular.ttf",
    ],
}
SEARCH_ROOTS = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
                "/System/Library/Fonts", "/Library/Fonts"]


@lru_cache(maxsize=1)
def _all_files():
    files = {}
    for bold in (True, False):
        out = sorted(glob.glob(str(APP_FONTS / "*.[ot]t[fc]")), key=lambda p: ("bold" in p.lower()) != bold)
        for pat in CANDIDATES[bold]:
            if pat.startswith("**/"):
                for root in SEARCH_ROOTS:
                    out += sorted(glob.glob(f"{root}/{pat}", recursive=True))
            elif os.path.exists(pat):
                out.append(pat)
        files[bold] = list(dict.fromkeys(out))
    return files


@lru_cache(maxsize=256)
def _cmap(path):
    try:
        from fontTools.ttLib import TTFont
        return set(TTFont(path, lazy=True, fontNumber=0).getBestCmap().keys())
    except Exception:
        return None


def _probe(text):
    """A representative non-Latin character from the text (or 'A')."""
    for ch in text or "":
        if ord(ch) > 0x2FF and not ch.isspace() and not (0x2000 <= ord(ch) <= 0x206F):
            return ord(ch)
    return ord("A")


@lru_cache(maxsize=64)
def _pick(bold, probe):
    for path in _all_files()[bold]:
        cm = _cmap(path)
        if cm is None or probe in cm:
            return path
    return None


def font(size, bold=False, text=""):
    path = _pick(bold, _probe(text)) or _pick(not bold, _probe(text))
    kw = {"layout_engine": ImageFont.Layout.RAQM} if RAQM else {}
    if path:
        return _load(path, size, kw.get("layout_engine"))
    return ImageFont.load_default(size)


@lru_cache(maxsize=128)
def _load(path, size, engine):
    return ImageFont.truetype(path, size, layout_engine=engine) if engine is not None else ImageFont.truetype(path, size)


def text_width(draw, txt, f):
    return draw.textlength(txt, font=f)


def wrap(draw, txt, f, max_w):
    words, lines, cur = txt.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------------------------------------------------
# Complex-script text (Odia, Hindi, Bengali, Tamil…) needs "shaping": letters join into conjuncts and vowel
# signs move. Pillow does this with libraqm, but on Windows Pillow's raqm only works if a separate FriBiDi DLL
# is installed – without it Indian-language text renders broken. When raqm is missing we shape with HarfBuzz
# (uharfbuzz) and draw glyphs with FreeType (freetype-py); both ship Windows wheels.
try:
    import freetype as _ft
    import uharfbuzz as _hb
    HB = True
except Exception:  # pragma: no cover
    HB = False

from PIL import Image, ImageDraw  # noqa: E402

SHAPING = "raqm" if RAQM else ("harfbuzz" if HB else "basic")


@lru_cache(maxsize=32)
def _hb_font(path, index):
    blob = _hb.Blob(open(path, "rb").read())
    face = _hb.Face(blob, index)
    f = _hb.Font(face)
    return f, face.upem


@lru_cache(maxsize=64)
def _ft_face(path, index, size):
    face = _ft.Face(path, index)
    face.set_pixel_sizes(0, size)
    return face


def _shape(text, font):
    hbf, upem = _hb_font(font.path, getattr(font, "index", 0) or 0)
    buf = _hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    _hb.shape(hbf, buf, {"kern": True, "liga": True})
    k = font.size / upem
    return [(i.codepoint, p.x_advance * k, p.x_offset * k, p.y_offset * k) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]


def shaped_width(text, font):
    return sum(g[1] for g in _shape(text, font))


@lru_cache(maxsize=4096)
def _glyph(path, index, size, gid):
    face = _ft_face(path, index, size)
    face.load_glyph(gid, _ft.FT_LOAD_DEFAULT | _ft.FT_LOAD_NO_BITMAP)
    face.glyph.render(_ft.FT_RENDER_MODE_NORMAL)
    bm = face.glyph.bitmap
    if bm.width == 0 or bm.rows == 0:
        return None, 0, 0
    img = Image.frombytes("L", (bm.width, bm.rows), bytes(bm.buffer), "raw", "L", bm.pitch)
    return img, face.glyph.bitmap_left, face.glyph.bitmap_top


def shaped_mask(text, font):
    """Return (L-mode mask, ascent, descent) for one line of text."""
    ascent, descent = font.getmetrics()
    glyphs = _shape(text, font)
    width = int(sum(g[1] for g in glyphs)) + font.size  # slack for overhangs
    pad = font.size // 2
    mask = Image.new("L", (width + 2 * pad, ascent + descent + 2 * pad), 0)
    pen = pad
    idx = getattr(font, "index", 0) or 0
    for gid, adv, xo, yo in glyphs:
        g, left, top = _glyph(font.path, idx, font.size, gid)
        if g is not None:
            x = int(round(pen + xo + left))
            y = int(round(pad + ascent - yo - top))
            mask.paste(ImageChops_lighter(mask, g, x, y), (x, y))
        pen += adv
    return mask, pad, ascent, descent, int(sum(g[1] for g in glyphs))


def ImageChops_lighter(mask, g, x, y):
    """Combine overlapping glyphs (e.g. vowel signs) without erasing each other."""
    from PIL import ImageChops
    region = mask.crop((x, y, x + g.width, y + g.height))
    return ImageChops.lighter(region, g)


def _use_hb(font):
    return SHAPING == "harfbuzz" and font is not None and isinstance(getattr(font, "path", None), (str, os.PathLike))


class ShapedDraw(ImageDraw.ImageDraw):
    """ImageDraw whose text()/textlength() use HarfBuzz shaping when Pillow's raqm is unavailable."""

    def textlength(self, text, font=None, *args, **kwargs):
        if _use_hb(font):
            return shaped_width(text, font)
        return super().textlength(text, font=font, *args, **kwargs)

    def text(self, xy, text, fill=None, font=None, anchor=None, *args, **kwargs):
        if not _use_hb(font) or not text:
            return super().text(xy, text, fill=fill, font=font, anchor=anchor, *args, **kwargs)
        mask, pad, ascent, descent, w = shaped_mask(text, font)
        a = (anchor or "la") + "a"
        h_anchor, v_anchor = a[0], a[1]
        x, y = xy
        x0 = x - {"l": 0, "m": w / 2, "r": w}.get(h_anchor, 0)
        baseline = {"a": y + ascent, "t": y + ascent, "m": y + (ascent - descent) / 2,
                    "s": y, "b": y - descent, "d": y - descent}.get(v_anchor, y + ascent)
        top = baseline - ascent
        color = fill if fill is not None else (0, 0, 0)
        self._image.paste(color, (int(round(x0 - pad)), int(round(top - pad))), mask)


def Draw(im):
    d = ShapedDraw(im)
    d._image = im
    return d
