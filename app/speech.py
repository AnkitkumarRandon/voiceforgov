"""Server-side speech-to-text for channels where the browser can't transcribe (WhatsApp voice notes,
browsers without Web Speech API). Uses Sarvam AI (Indic ASR) when SARVAM_API_KEY is set, otherwise
Gemini (audio understanding, same rotating GEMINI_API_KEYS). The provider is isolated here so
Bhashini / AI4Bharat IndicConformer can be swapped in.
"""
import base64
import logging

import httpx

from .config import settings

log = logging.getLogger("aajeevika.speech")

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
LANG_CODES = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN"}


def stt_available() -> bool:
    return bool(settings.sarvam_api_key or settings.llm_enabled)


LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu"}
GEMINI_AUDIO_MAX = 15 * 1024 * 1024   # inline request limit is ~20 MB


def transcribe(audio: bytes, content_type: str, lang: str | None = None) -> str | None:
    if not audio:
        return None
    if settings.sarvam_api_key:
        text = _sarvam(audio, content_type, lang)
        if text:
            return text
    return _gemini(audio, content_type, lang)


def _gemini(audio: bytes, content_type: str, lang: str | None) -> str | None:
    from . import llm

    if not settings.llm_enabled or len(audio) > GEMINI_AUDIO_MAX:
        return None
    hint = f" The speaker most likely uses {LANG_NAMES[lang]}." if lang in LANG_NAMES else ""
    body = {
        "contents": [{"parts": [
            {"inlineData": {"mimeType": (content_type or "audio/ogg").split(";")[0], "data": base64.b64encode(audio).decode()}},
            {"text": "Transcribe this voice note exactly, in the language and script it is spoken in "
                     f"(Hindi in Devanagari, and so on).{hint} Reply with only the transcript, or an empty reply if nothing is said."},
        ]}],
        "generationConfig": {"temperature": 0},
    }
    try:
        resp = llm.generate(body, timeout=30)
    except llm.GeminiUnavailable as e:
        log.warning("Gemini STT unavailable: %s", e)
        return None
    parts = ((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts", [])
    text = " ".join(p.get("text", "") for p in parts).strip().strip('"')
    return text or None


def _sarvam(audio: bytes, content_type: str, lang: str | None) -> str | None:
    ext = {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/webm": "webm",
           "audio/mp4": "m4a", "audio/amr": "amr"}.get((content_type or "").split(";")[0], "wav")
    try:
        r = httpx.post(
            SARVAM_STT_URL,
            headers={"api-subscription-key": settings.sarvam_api_key},
            files={"file": (f"audio.{ext}", audio, content_type or "audio/wav")},
            data={"model": "saarika:v2.5", "language_code": LANG_CODES.get(lang or "", "unknown")},
            timeout=30,
        )
        r.raise_for_status()
        return (r.json().get("transcript") or "").strip() or None
    except (httpx.HTTPError, ValueError) as e:
        log.warning("STT failed: %s", e)
        return None


def fetch_media(url: str) -> tuple[bytes, str] | None:
    """Download channel media (Twilio media URLs need basic auth)."""
    auth = (settings.twilio_sid, settings.twilio_token) if settings.twilio_sid else None
    try:
        r = httpx.get(url, auth=auth, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("content-type", "audio/ogg")
    except httpx.HTTPError as e:
        log.warning("media download failed: %s", e)
        return None
