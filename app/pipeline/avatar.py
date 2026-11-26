"""Built-in 2D presenter.

Drawn procedurally (no external service, no GPU), with lip-sync driven by the
speech audio (6 mouth shapes), natural blinking and a slight head motion.
Sprites are pre-rendered once, so per-frame cost is just a paste.
"""
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from ..config import OUTFITS, SKIN_TONES

SS = 2  # supersampling factor for smooth edges
BODY_W, BODY_H = 520, 560
HEAD_W, HEAD_H = 300, 340
HEAD_POS = (110, 20)  # head sprite position inside body sprite
MOUTH_LEVELS = 5


def _shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c[:3])


def _s(*xs):
    return [int(x * SS) for x in xs]


class Presenter:
    def __init__(self, preset="anchor_f", skin="wheat", outfit="navy"):
        self.gender = "male" if preset == "anchor_m" else "female"
        self.skin = SKIN_TONES.get(skin, SKIN_TONES["wheat"])
        self.outfit = OUTFITS.get(outfit, OUTFITS["navy"])
        self.hair = (28, 22, 20)
        self.body = self._draw_body()
        self.heads = {(m, b): self._draw_head(m, b) for m in range(MOUTH_LEVELS + 1) for b in (0, 1)}

    # ------------------------------------------------------------ body
    def _draw_body(self):
        im = Image.new("RGBA", (BODY_W * SS, BODY_H * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        skin, cloth = self.skin, self.outfit
        dark = _shade(cloth, 0.72)

        if self.gender == "female":
            # long hair falling behind the shoulders
            d.rounded_rectangle(_s(150, 120, 370, 420), radius=90 * SS, fill=self.hair)

        # neck
        d.rounded_rectangle(_s(222, 250, 298, 360), radius=18 * SS, fill=_shade(skin, 0.92))
        d.ellipse(_s(222, 300, 298, 345), fill=_shade(skin, 0.82))

        # shoulders / torso
        d.ellipse(_s(30, 320, 490, 820), fill=cloth)

        if self.gender == "male":
            # shirt V, tie, lapels
            d.polygon(_s(205, 328, 315, 328, 260, 470), fill=(240, 242, 246))
            d.polygon(_s(250, 345, 270, 345, 276, 362, 260, 372, 244, 362), fill=(150, 20, 30))
            d.polygon(_s(246, 368, 274, 368, 284, 470, 260, 500, 236, 470), fill=(170, 26, 38))
            d.polygon(_s(205, 328, 190, 345, 238, 470, 260, 470), fill=dark)
            d.polygon(_s(315, 328, 330, 345, 282, 470, 260, 470), fill=dark)
            d.line(_s(205, 328, 240, 470), fill=_shade(cloth, 0.55), width=3 * SS)
            d.line(_s(315, 328, 280, 470), fill=_shade(cloth, 0.55), width=3 * SS)
        else:
            # blouse neckline + draped stole across one shoulder
            d.ellipse(_s(214, 318, 306, 400), fill=_shade(skin, 0.95))
            d.rectangle(_s(214, 318, 306, 352), fill=_shade(skin, 0.95))
            accent = (196, 150, 52)
            d.polygon(_s(120, 340, 185, 325, 360, 560, 270, 560), fill=_shade(cloth, 1.25))
            d.line(_s(185, 325, 360, 560), fill=accent, width=7 * SS)
            d.line(_s(120, 340, 270, 560), fill=accent, width=4 * SS)

        # lapel mic
        d.rounded_rectangle(_s(330, 400, 344, 422), radius=4 * SS, fill=(20, 20, 22))
        d.line(_s(337, 422, 337, 470), fill=(25, 25, 28), width=2 * SS)

        return im.resize((BODY_W, BODY_H), Image.LANCZOS)

    # ------------------------------------------------------------ head
    def _draw_head(self, mouth, blink):
        im = Image.new("RGBA", (HEAD_W * SS, HEAD_H * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        skin = self.skin
        hair = self.hair
        cx, cy = 150, 170

        if self.gender == "female":
            d.ellipse(_s(46, 40, 254, 262), fill=hair)  # volume behind face

        # ears
        for ex in (58, 242):
            d.ellipse(_s(ex - 15, 148, ex + 15, 196), fill=_shade(skin, 0.9))
        # face
        d.ellipse(_s(cx - 92, cy - 118, cx + 92, cy + 115), fill=skin)
        # subtle jaw shading
        shade = Image.new("RGBA", im.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shade)
        sd.ellipse(_s(cx - 92, cy + 30, cx + 92, cy + 120), fill=(*_shade(skin, 0.86), 90))
        mask = Image.new("L", im.size, 0)
        ImageDraw.Draw(mask).ellipse(_s(cx - 92, cy - 118, cx + 92, cy + 115), fill=255)
        shade.putalpha(ImageChops.multiply(shade.getchannel("A"), mask))
        im.alpha_composite(shade)
        d = ImageDraw.Draw(im)

        # hair
        if self.gender == "male":
            d.chord(_s(50, 40, 250, 220), start=188, end=352, fill=hair)
            d.rectangle(_s(57, 120, 68, 170), fill=hair)
            d.rectangle(_s(232, 120, 243, 170), fill=hair)
        else:
            d.chord(_s(52, 38, 248, 230), start=185, end=355, fill=hair)
            d.pieslice(_s(40, 50, 175, 230), start=180, end=280, fill=hair)  # side-swept fringe
            for ex in (58, 242):  # earrings
                d.ellipse(_s(ex - 6, 196, ex + 6, 208), fill=(212, 175, 55))

        # eyebrows
        brow = _shade(hair, 1.2)
        d.line(_s(98, 136, 112, 130, 134, 132), fill=brow, width=6 * SS, joint="curve")
        d.line(_s(166, 132, 188, 130, 202, 136), fill=brow, width=6 * SS, joint="curve")

        # eyes
        for ex in (116, 184):
            if blink:
                d.arc(_s(ex - 14, 152, ex + 14, 168), start=10, end=170, fill=_shade(skin, 0.5), width=3 * SS)
            else:
                d.ellipse(_s(ex - 15, 151, ex + 15, 169), fill=(250, 248, 245))
                d.ellipse(_s(ex - 8, 152, ex + 8, 168), fill=(70, 44, 28))
                d.ellipse(_s(ex - 4, 156, ex + 4, 164), fill=(15, 10, 8))
                d.ellipse(_s(ex + 2, 154, ex + 6, 158), fill=(255, 255, 255))
                d.arc(_s(ex - 16, 149, ex + 16, 171), start=190, end=350, fill=_shade(skin, 0.45), width=3 * SS)

        # nose
        d.line(_s(150, 168, 145, 202, 152, 206), fill=_shade(skin, 0.75), width=3 * SS, joint="curve")
        d.arc(_s(136, 196, 150, 210), start=90, end=200, fill=_shade(skin, 0.7), width=2 * SS)
        d.arc(_s(150, 196, 164, 210), start=-20, end=90, fill=_shade(skin, 0.7), width=2 * SS)

        # mouth
        lip = (176, 78, 84) if self.gender == "female" else _shade(skin, 0.68)
        my = 238
        if mouth == 0:
            d.arc(_s(128, my - 10, 172, my + 6), start=20, end=160, fill=lip, width=4 * SS)
        else:
            h = 3 + mouth * 4.2
            w = 22 - mouth * 0.8
            d.ellipse(_s(150 - w, my - h / 2, 150 + w, my + h / 2 + 2), fill=(70, 22, 28), outline=lip, width=3 * SS)
            if mouth >= 2:
                d.chord(_s(150 - w + 3, my - h / 2 + 2, 150 + w - 3, my - h / 2 + 10), start=180, end=360, fill=(245, 245, 240))
            if mouth >= 3:
                d.ellipse(_s(150 - w / 2, my + h / 2 - 6, 150 + w / 2, my + h / 2 + 1), fill=(190, 80, 90))

        if self.gender == "female":
            blush = Image.new("RGBA", im.size, (0, 0, 0, 0))
            bd = ImageDraw.Draw(blush)
            for bx in (104, 196):
                bd.ellipse(_s(bx - 16, 196, bx + 16, 214), fill=(230, 120, 120, 45))
            blush = blush.filter(ImageFilter.GaussianBlur(6 * SS))
            im.alpha_composite(blush)

        return im.resize((HEAD_W, HEAD_H), Image.LANCZOS)


@lru_cache(maxsize=8)
def get_presenter(preset, skin, outfit):
    return Presenter(preset, skin, outfit)
