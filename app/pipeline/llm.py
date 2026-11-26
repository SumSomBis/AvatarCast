"""Script-writer providers: Claude (paid), Google Gemini (free tier), Groq (free tier).

Each provider takes (system prompt, user prompt) and returns (text, model_name).
"""
import os
import re

import httpx

from .. import settings
from ..config import DEFAULT_CLAUDE_MODEL

GEMINI_BASE = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
GROQ_BASE = os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1")

PROVIDERS = {"claude": "anthropic_api_key", "gemini": "gemini_api_key", "groq": "groq_api_key"}
LABELS = {"claude": "Claude", "gemini": "Gemini", "groq": "Groq"}


def pick_writer():
    """The writer to use, or None (then the user's text is used as-is)."""
    choice = settings.get("script_writer") or "auto"
    if choice in PROVIDERS:
        return choice if settings.get(PROVIDERS[choice]) else None
    for name, key in PROVIDERS.items():
        if settings.get(key):
            return name
    return None


def write(system, user, writer):
    return {"claude": _claude, "gemini": _gemini, "groq": _groq}[writer](system, user)


# ------------------------------------------------------------------ Claude
def _claude(system, user):
    import anthropic
    client = anthropic.Anthropic(api_key=settings.get("anthropic_api_key"))
    model = settings.get("claude_model") or DEFAULT_CLAUDE_MODEL
    msg = client.messages.create(model=model, max_tokens=6000, system=system,
                                 messages=[{"role": "user", "content": user}])
    return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text"), model


# ------------------------------------------------------------------ Gemini
_gemini_models = {}


def _gemini_candidates(key):
    """Text models this key may call, best first: newest stable Flash, then Flash-Lite (bigger free quota)."""
    if key in _gemini_models:
        return _gemini_models[key]
    r = httpx.get(f"{GEMINI_BASE}/v1beta/models", params={"pageSize": 200},
                  headers={"x-goog-api-key": key}, timeout=30)
    r.raise_for_status()
    skip = ("tts", "live", "image", "audio", "embedding", "transcribe", "translate", "thinking", "robotics", "computer")
    rows = []
    for m in r.json().get("models", []):
        name = m.get("name", "").removeprefix("models/")
        if "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        if not name.startswith("gemini") or "flash" not in name or any(s in name for s in skip):
            continue
        ver = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
        stable = not any(t in name for t in ("preview", "exp"))
        lite = "lite" in name
        rows.append(((not lite, stable, float(ver.group(1)) if ver else 0.0, -len(name)), name))
    names = [n for _, n in sorted(rows, reverse=True)]
    _gemini_models[key] = names
    return names


def _gemini(system, user):
    key = settings.get("gemini_api_key")
    fixed = (settings.get("gemini_model") or "").strip()
    models = [fixed] if fixed else _gemini_candidates(key)[:4]
    if not models:
        raise RuntimeError("Gemini: no text models available for this key")
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json", "maxOutputTokens": 8192}}
    last = None
    for model in models:
        r = httpx.post(f"{GEMINI_BASE}/v1beta/models/{model}:generateContent", json=body,
                       headers={"x-goog-api-key": key}, timeout=120)
        if r.status_code in (404, 429, 503) and not fixed:
            last = f"{model}: HTTP {r.status_code} {r.text[:200]}"
            continue  # out of free quota / unavailable -> try the next model
        if r.status_code >= 400:
            raise RuntimeError(f"Gemini {model}: HTTP {r.status_code} {r.text[:300]}")
        cands = r.json().get("candidates") or []
        if not cands:
            raise RuntimeError(f"Gemini {model}: empty response {r.text[:300]}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return text, model
    raise RuntimeError("Gemini: all models refused (free daily quota used up?) – " + str(last))


# ------------------------------------------------------------------ Groq
# Preferred model families, best first. The live model list from Groq decides what actually exists,
# so a retired model can never break the writer.
GROQ_PREFERENCE = ("gpt-oss-120b", "llama-4-maverick", "llama-4-scout", "qwen3", "kimi", "llama-3.3-70b", "gpt-oss-20b", "llama")
GROQ_SKIP = ("whisper", "guard", "tts", "playai", "orpheus", "compound", "distil", "prompt", "embed", "vision")
_groq_models = {}


def _groq_candidates(key):
    if key in _groq_models:
        return _groq_models[key]
    r = httpx.get(f"{GROQ_BASE}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    r.raise_for_status()
    ids = [m["id"] for m in r.json().get("data", []) if m.get("active", True)]
    ids = [i for i in ids if not any(s in i.lower() for s in GROQ_SKIP)]

    def rank(i):
        low = i.lower()
        for n, pref in enumerate(GROQ_PREFERENCE):
            if pref in low:
                return n
        return len(GROQ_PREFERENCE)

    names = sorted(ids, key=lambda i: (rank(i), i))
    _groq_models[key] = names
    return names


def _groq_call(key, model, system, user, json_mode):
    body = {"model": model, "temperature": 0.4, "max_tokens": 8000,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"   # keep thinking short so the answer fits in max_tokens
    return httpx.post(f"{GROQ_BASE}/chat/completions", headers={"Authorization": f"Bearer {key}"}, timeout=180, json=body)


def _groq(system, user):
    key = settings.get("groq_api_key")
    fixed = (settings.get("groq_model") or "").strip()
    models = [fixed] if fixed else _groq_candidates(key)[:4]
    if not models:
        raise RuntimeError("Groq: no chat models available for this key")
    last = None
    for model in models:
        r = _groq_call(key, model, system, user, json_mode=True)
        if r.status_code == 400 and ("json_validate_failed" in r.text or "failed_generation" in r.text):
            # Strict JSON mode sometimes returns nothing (common with reasoning models and long Indian-language
            # scripts). Retry without it – the prompt already asks for JSON and script_gen extracts it.
            r = _groq_call(key, model, system, user, json_mode=False)
        if r.status_code in (400, 404, 429, 503) and not fixed:
            last = f"{model}: HTTP {r.status_code} {r.text[:200]}"
            continue  # retired / rate-limited / no JSON mode -> try the next model
        if r.status_code >= 400:
            raise RuntimeError(f"Groq {model}: HTTP {r.status_code} {r.text[:300]}"
                               + (" – clear 'Groq model' in Settings to auto-pick" if r.status_code == 404 else ""))
        return r.json()["choices"][0]["message"]["content"], model
    raise RuntimeError("Groq: all models refused – " + str(last))
