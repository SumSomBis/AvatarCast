# AvatarCast Studio – compatibility audit (25 Oct 2026)

**How it was tested:** a fresh **Python 3.14** environment (your version) with the **newest release of every library**, and with all deprecation and future warnings treated as errors. Outside services (Gemini, Groq, Azure, Sarvam, HeyGen, D-ID, the Kaggle GPU server) were replaced by local stand-ins that follow their current documented request and response formats. The GPU notebook's install was tested separately on Python 3.13, the version Kaggle runs today.

**Result: 17/17 test groups pass**, with no deprecation warnings from AvatarCast code. `check_modules.py` passes every offline module on Python 3.14.

## Library versions verified
| Library | Version tested | Status |
|---|---|---|
| Python | 3.14.6 | ✅ |
| fastapi / starlette / uvicorn | 0.162.0 / 1.10.0 / 0.54.0 | ✅ |
| python-multipart | 0.0.32 | ✅ (checker updated for its module rename to `python_multipart`) |
| pillow | 13.0.0 | ✅ no deprecated calls (removed `getdata()` from the checker) |
| numpy | 2.5.4 | ✅ |
| uharfbuzz / freetype-py | 0.57.0 / 2.5.1 | ✅ new: Indic text on Windows |
| fonttools | 4.67.0 | ✅ |
| anthropic | 2.3.0 | ✅ |
| httpx | 0.28.1 | ✅ |
| edge-tts | 7.3.1 | ✅ now updated automatically on every start |
| truststore | 0.10.5 | ✅ new: uses the Windows certificate store |
| gTTS / espeakng-loader / pyttsx3 | 2.5.4 / 0.2.4 / 2.99 | ✅ |
| apscheduler | 3.11.3 (kept below 4, whose API differs) | ✅ |
| GPU server: torch / numpy / librosa / basicsr / gfpgan | 2.14 / 2.5 / 1.0 / 1.4.2 (patched) / 1.3.8 on Python 3.13 | ✅ |

## Problems found and fixed
| # | Module | Problem | Fix |
|---|---|---|---|
| 1 | Voice (`tts.py`) | **Microsoft's free Edge voices have no Odia**, so Odia always fell back to the robotic voice | Added **Azure Speech** (free F0 tier, has Odia) and **Sarvam AI Bulbul** (Indian TTS, Odia) engines; the brief page warns when Odia has no voice key |
| 2 | Voice | Voice names were hard-coded, so a renamed or retired voice would break | Voices are chosen from each service's **live voice list** by language and gender |
| 3 | Voice | Robotic fallback happened silently | The video status shows **"⚠ ROBOTIC BACKUP VOICE"** and the reason; `check_modules.py voice` shows it too |
| 4 | Voice | Campus/office HTTPS inspection blocks Python's certificate check | `truststore`: Python uses the Windows certificate store |
| 5 | Text (`fonts.py`, `compositor.py`) | **On Windows, Pillow can't join Indic letters** (it needs a separate FriBiDi DLL), so Hindi and Odia headlines and captions render broken | New HarfBuzz + FreeType renderer, used automatically when Pillow's raqm is missing; output matches raqm pixel-for-pixel in width |
| 6 | Writer (`llm.py`) | Groq retired `llama-3.3-70b-versatile` | Groq model is picked from the live model list, with fallback |
| 7 | Writer | Groq JSON mode fails on reasoning models (`json_validate_failed`) | Automatic retry without JSON mode; `reasoning_effort=low` for gpt-oss |
| 8 | GPU notebook | Python 3.13 on Kaggle: old version pins, basicsr won't build, NumPy 2 removed names, PyTorch 2.6 `weights_only`, missing import path | Pins removed, basicsr patched, NumPy compatibility layer, `torch.load` fix, path fix |
| 9 | GPU notebook | Long bulletins ran out of memory | Rendered in 20-second parts, then joined; photo downscaled to 512 px |
| 10 | Installer (`run.bat`) | Libraries installed only on the first run | Checks and updates every start; stops with a visible error on failure |

## APIs checked against current documentation
| Service | Endpoint used | Status |
|---|---|---|
| Google Gemini | `POST /v1beta/models/{model}:generateContent` (systemInstruction, responseMimeType JSON) | ✅ current |
| Groq | `POST https://api.groq.com/openai/v1/chat/completions`, `reasoning_effort` for gpt-oss only | ✅ current |
| Anthropic | Messages API, model `claude-sonnet-5-5` | ✅ current |
| Azure Speech | `GET /cognitiveservices/voices/list`, `POST /cognitiveservices/v1` (SSML) | ✅ current |
| Sarvam AI | `POST https://api.sarvam.ai/text-to-speech` (`text`, `language_code=od-IN`, `bulbul:v3`) | ✅ current |
| HeyGen | `upload.heygen.com/v1/talking_photo`, `/v2/video/generate` (voice type audio) | ✅ current |
| D-ID | `/talks` with script type audio | ✅ documented (2023 examples, no deprecation notice) |

## Not testable from here (check on your PC)
- Real calls to Microsoft, Google, Azure and Sarvam: this workspace has no access to them. Run `check_modules.py` on your PC.
- The SadTalker model itself on the Kaggle GPU (blocked here). Its install and all compatibility fixes were verified on Python 3.13.
