"""Brief -> broadcast script.

Uses Claude, Gemini or Groq (see llm.py) when a key is configured. Without a key (or in
"use my text" mode) it builds the script directly from the context the user typed.
"""
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

from .. import settings
from ..config import FORMATS, LANGUAGES
from . import llm

SYSTEM = """You are the senior scriptwriter for a public-service broadcaster in India (radio and TV).
You turn an editor's brief into a script that an on-screen AI presenter will read aloud.

Rules:
- Use ONLY facts present in the brief/context. Never invent names, numbers, dates, quotes or places.
  If something important is missing, write around it and list it under "fact_check".
- Neutral, factual, broadcast style. Short spoken sentences. No markdown, no emojis, no stage directions
  inside narration. Write numbers the way a presenter would say them.
- Write the narration and on-screen text in the requested language and script (e.g. Hindi in Devanagari,
  Odia in Odia script).
- Respect the target duration using the words-per-second figure given.

Return ONLY valid JSON with this shape:
{
  "title": "short programme title",
  "segments": [
    {"heading": "on-screen headline, max 7 words",
     "narration": "exactly what the presenter says",
     "keypoints": ["2-4 short on-screen bullets, max 8 words each"],
     "image_query": "2-4 English words for a stock photo search, or empty"}
  ],
  "ticker": ["4-8 short ticker lines"],
  "fact_check": ["claims an editor should verify before broadcast"]
}
The first segment is the presenter's greeting/opening; the last is the sign-off."""


# Unicode block of each language's script, used to verify the script really is in that language.
SCRIPT_RANGE = {"hi": (0x0900, 0x097F), "mr": (0x0900, 0x097F), "or": (0x0B00, 0x0B7F), "bn": (0x0980, 0x09FF),
                "ta": (0x0B80, 0x0BFF), "te": (0x0C00, 0x0C7F)}
NATIVE = {"en": "English", "hi": "हिन्दी (Hindi, Devanagari script)", "mr": "मराठी (Marathi, Devanagari script)",
          "or": "ଓଡ଼ିଆ (Odia, Odia script)", "bn": "বাংলা (Bengali, Bengali script)", "ta": "தமிழ் (Tamil, Tamil script)",
          "te": "తెలుగు (Telugu, Telugu script)"}


def script_share(text, lang):
    """Fraction of letters in `text` written in `lang`'s own script (1.0 for English)."""
    if lang not in SCRIPT_RANGE:
        return 1.0
    lo, hi = SCRIPT_RANGE[lang]
    letters = [c for c in text if c.isalpha() or lo <= ord(c) <= hi]
    if not letters:
        return 0.0
    return sum(1 for c in letters if lo <= ord(c) <= hi) / len(letters)


def _script_text(script):
    return " ".join(sg.get("narration", "") + " " + sg.get("heading", "") for sg in script.get("segments", []))


def _target_words(brief):
    lang = LANGUAGES.get(brief.get("language", "en"), LANGUAGES["en"])
    dur = max(20, int(brief.get("duration", 90)))
    return int(dur * lang["wps"]), lang["wps"], dur


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("Model did not return JSON")
    return json.loads(text[start:end + 1])


def _normalise(script, brief):
    segs = []
    for s in script.get("segments", []):
        narration = (s.get("narration") or "").strip()
        if not narration:
            continue
        segs.append({
            "heading": (s.get("heading") or "").strip()[:80],
            "narration": narration,
            "keypoints": [k.strip() for k in (s.get("keypoints") or []) if k and k.strip()][:4],
            "image_query": (s.get("image_query") or "").strip(),
            "image": s.get("image") or "",
        })
    if not segs:
        raise ValueError("Script has no segments")
    return {
        "title": (script.get("title") or brief.get("title") or "Untitled").strip(),
        "segments": segs,
        "ticker": [t.strip() for t in (script.get("ticker") or []) if t and t.strip()],
        "fact_check": script.get("fact_check") or [],
        "generated_by": script.get("generated_by", "claude"),
    }


def fetch_rss(url, limit=8):
    """Pull headlines + summaries from an RSS/Atom feed to use as context."""
    req = urllib.request.Request(url, headers={"User-Agent": "AvatarCast/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return parse_feed(r.read(), limit)


def parse_feed(data, limit=8):
    """Headlines + summaries from RSS/Atom XML bytes, one '- title. summary' line each."""
    root = ET.fromstring(data)
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title = desc = ""
        for ch in it:
            t = ch.tag.split("}")[-1]
            if t == "title":
                title = (ch.text or "").strip()
            elif t in ("description", "summary", "content") and not desc:
                desc = re.sub(r"<[^>]+>", " ", ch.text or "").strip()
        if title:
            items.append(f"- {title}. {desc[:400]}")
        if len(items) >= limit:
            break
    return "\n".join(items)


def generate(brief):
    """Return a normalised script dict for a brief."""
    if brief.get("rss_url") and not brief.get("_rss_loaded"):
        feed = fetch_rss(brief["rss_url"], int(brief.get("rss_items", 6)))
        brief["context"] = (brief.get("context", "") + "\n\nLatest items from feed:\n" + feed).strip()
        brief["_rss_loaded"] = True

    writer = llm.pick_writer()
    if brief.get("mode") == "verbatim" or not writer:
        return fallback(brief)

    words, wps, dur = _target_words(brief)
    lang = LANGUAGES.get(brief.get("language", "en"), LANGUAGES["en"])
    radio = ""
    if brief.get("output") == "radio":
        radio = ("\nOUTPUT: RADIO – audio only, there is no screen and no presenter on camera. Listeners cannot see "
                 "anything, so never refer to pictures or on-screen text. Say the channel name in the opening and the "
                 "sign-off. Repeat the most important number (such as a helpline) once more near the end. Headings, "
                 "keypoints and image_query are only internal labels; ticker may be an empty list.")
        if brief.get("ai_disclosure", "1") != "0":
            radio += " End the sign-off with one short sentence saying this bulletin was read by an AI-generated voice."
    user = f"""Brief from the editor
Programme title: {brief.get('title') or '(suggest one)'}
Format: {FORMATS.get(brief.get('format'), brief.get('format'))}
Channel: {brief.get('channel_name') or settings.get('channel_name')}
Language: {NATIVE.get(brief.get('language', 'en'), lang['name'])}
IMPORTANT: write ALL headings, narration, keypoints and ticker lines in {NATIVE.get(brief.get('language', 'en'), lang['name'])}.
If the facts below are in another language, translate them. Proper names (people, places) in that script too.
Tone: {brief.get('tone') or 'neutral, authoritative'}
Audience: {brief.get('audience') or 'general public'}
Presenter name (for greeting, optional): {brief.get('presenter_name') or 'none'}
Today's date: {datetime.now().strftime('%d %B %Y')}
Target duration: {dur} seconds (~{words} spoken words at {wps} words/sec)
Extra instructions: {brief.get('instructions') or 'none'}{radio}

Context, facts and situation:
{brief.get('context') or '(none provided)'}

Sources (for your reference, do not read URLs aloud): {brief.get('sources') or 'none'}"""

    code = brief.get("language", "en")
    text, model = llm.write(SYSTEM, user, writer)
    script = _extract_json(text)
    if script_share(_script_text(script), code) < 0.6:
        # The model answered in the language of the facts (usually English) – ask again, firmly.
        retry = (user + f"\n\nYOUR PREVIOUS ANSWER WAS NOT IN {NATIVE[code]}. Rewrite every heading, narration, "
                 f"keypoint and ticker line in {NATIVE[code]} only. Return only the JSON.")
        text, model = llm.write(SYSTEM, retry, writer)
        script = _extract_json(text)
        if script_share(_script_text(script), code) < 0.6:
            tip = ("Click Write script again, or paste the facts in " + LANGUAGES[code]["name"] if writer == "gemini"
                   else "Switch Settings → Script writer to Gemini – it handles Indian languages best")
            raise RuntimeError(f"The AI writer ({llm.LABELS[writer]} {model}) kept answering in English instead of "
                               f"{LANGUAGES[code]['name']}. {tip}.")
    script["generated_by"] = f"{llm.LABELS[writer]} ({model})"
    return _normalise(script, brief)


GREET = {
    "en": ("Hello and welcome to {ch}. Here is {title}.", "That's all for now. Thank you for watching {ch}."),
    "hi": ("नमस्कार, {ch} में आपका स्वागत है। प्रस्तुत है {title}।", "अभी के लिए इतना ही। {ch} देखने के लिए धन्यवाद।"),
    "or": ("ନମସ୍କାର, {ch} କୁ ସ୍ୱାଗତ। ଉପସ୍ଥାପନା {title}।", "ଏତିକି ଥିଲା ଆଜିର ଖବର। {ch} ଦେଖିଥିବାରୁ ଧନ୍ୟବାଦ।"),
}
# Radio sign-off ("thank you for listening") and the spoken AI-voice note
RADIO_BYE = {
    "en": ("That's all for now. Thank you for listening to {ch}.", "This bulletin was read by an AI-generated voice."),
    "hi": ("अभी के लिए इतना ही। {ch} सुनने के लिए धन्यवाद।", "यह बुलेटिन एआई से बनी आवाज़ में पढ़ा गया।"),
    "or": ("ଏତିକି ଥିଲା ଆଜିର ଖବର। {ch} ଶୁଣିଥିବାରୁ ଧନ୍ୟବାଦ।", "ଏହି ବୁଲେଟିନ AI ସ୍ୱରରେ ପଢ଼ାଯାଇଛି।"),
}


def _short(sentence, n):
    w = sentence.split()
    return " ".join(w[:n]).rstrip(".,:;।") + ("…" if len(w) > n else "")


def fallback(brief):
    """Build a script straight from the user's text (no LLM)."""
    lang = brief.get("language", "en")
    if lang in SCRIPT_RANGE and script_share(brief.get("context") or "", lang) < 0.3:
        how = ("choose 'AI writes script' to translate it" if llm.pick_writer()
               else "add a free Gemini key in Settings and choose 'AI writes script' to translate it")
        raise RuntimeError(f"Your text is in English, not {LANGUAGES[lang]['name']}, so it can't be read out in "
                           f"{LANGUAGES[lang]['name']} as-is. Either {how}, or paste the text in {LANGUAGES[lang]['name']}.")
    ch = brief.get("channel_name") or settings.get("channel_name")
    title = brief.get("title") or "Today's bulletin"
    hello, bye = GREET.get(lang, GREET["en"])
    if brief.get("output") == "radio" and lang in RADIO_BYE:
        bye, note = RADIO_BYE[lang]
        if brief.get("ai_disclosure", "1") != "0":
            bye += " " + note
    context = (brief.get("context") or "").strip()
    blocks = [b.strip() for b in re.split(r"\n\s*\n|\n(?=\s*[-•*]\s)", context) if b.strip()]
    if len(blocks) == 1:
        # One long paragraph: split every ~3 sentences
        sents = re.split(r"(?<=[.!?।])\s+", blocks[0])
        blocks = [" ".join(sents[i:i + 3]) for i in range(0, len(sents), 3)]

    segs = [{"heading": title, "narration": hello.format(ch=ch, title=title), "keypoints": [], "image_query": ""}]
    for b in blocks:
        b = re.sub(r"^\s*[-•*]\s*", "", b).replace("\n", " ").strip()
        sents = [s for s in re.split(r"(?<=[.!?।])\s+", b) if s]
        heading = _short(sents[0], 7)
        kps = [_short(s, 11) for s in sents[:3]]
        segs.append({"heading": heading, "narration": b, "keypoints": kps, "image_query": ""})
    segs.append({"heading": ch, "narration": bye.format(ch=ch), "keypoints": [], "image_query": ""})
    ticker = [s["heading"] for s in segs[1:-1]][:8]
    return _normalise({"title": title, "segments": segs, "ticker": ticker, "fact_check": [],
                       "generated_by": "verbatim (no AI writer)"}, brief)
