"""Server-side speech-to-text for channels where the browser can't transcribe (WhatsApp voice notes,
browsers without Web Speech API). Uses Sarvam AI (Indic ASR) when SARVAM_API_KEY is set.
The provider is isolated here so Bhashini / AI4Bharat IndicConformer can be swapped in.
"""
import logging

import httpx

from .config import settings

log = logging.getLogger("aajeevika.speech")

SARVAM_STT_URL = "https://api.sarvam.ai/speech-to-text"
LANG_CODES = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN"}


def stt_available() -> bool:
    return bool(settings.sarvam_api_key)


def transcribe(audio: bytes, content_type: str, lang: str | None = None) -> str | None:
    if not stt_available() or not audio:
        return None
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
