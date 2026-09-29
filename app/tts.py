"""Text-to-speech for WhatsApp voice-note replies.

Providers, in order: Sarvam AI "bulbul" (Indic voices, when SARVAM_API_KEY is set), then Gemini TTS
(uses the same rotating GEMINI_API_KEYS). Both give 24 kHz 16-bit mono PCM, which is encoded to MP3
(WhatsApp accepts audio/mpeg) with lameenc, a pip wheel with no system dependencies.

A reply is spoken as separate segments (e.g. "Thanks, Ramesh ji." + the next question and options).
Each segment's PCM is cached on disk, so fixed questions are synthesised once per language and only
the changing part costs an API call. Finished MP3s are served from /media/tts/<name>.mp3 under
unguessable HMAC names, because Twilio must fetch them without credentials.
"""
import base64
import hashlib
import hmac
import io
import logging
import re
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from . import llm
from .config import settings

log = logging.getLogger("aajeevika.tts")

RATE = 24000
SARVAM_TTS_URL = "https://api.sarvam.ai/text-to-speech"
SARVAM_LANG = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN", "bn": "bn-IN", "ta": "ta-IN", "te": "te-IN"}
MAX_SEGMENT_CHARS = 450
MAX_TOTAL_CHARS = 1200
PAUSE = b"\x00\x00" * (RATE * 4 // 10)   # 0.4 s of silence between segments
KEEP_SECONDS = 2 * 24 * 3600
NAME_RE = re.compile(r"^[0-9a-f]{32}$")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="tts")
_warm_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts-warm")  # gentle on the TTS API
_warmed: set[str] = set()


def available() -> bool:
    return bool(settings.sarvam_api_key or settings.llm_enabled)


def _dir() -> Path:
    d = Path(settings.tts_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _name(*parts: str) -> str:
    key = (settings.admin_token or "tts").encode()
    return hmac.new(key, "\x1f".join(parts).encode(), hashlib.sha256).hexdigest()[:32]


def media_path(name: str) -> Path | None:
    if not NAME_RE.match(name or ""):
        return None
    p = _dir() / f"{name}.mp3"
    return p if p.exists() else None


# ------------------------------------------------------------ providers ----

def _sarvam(text: str, lang: str) -> bytes | None:
    """Tries SARVAM_TTS_MODEL/SPEAKER (default bulbul:v3 "priya"), then bulbul:v2 "anushka":
    speakers are tied to a model version and Sarvam answers 400 for a mismatch."""
    if not settings.sarvam_api_key:
        return None
    attempts = [(settings.sarvam_tts_model, settings.sarvam_tts_speaker), ("bulbul:v2", "anushka")]
    for model, speaker in dict.fromkeys(attempts):
        try:
            r = httpx.post(SARVAM_TTS_URL, timeout=settings.tts_timeout,
                           headers={"api-subscription-key": settings.sarvam_api_key},
                           json={"text": text, "target_language_code": SARVAM_LANG.get(lang, "hi-IN"),
                                 "model": model, "speaker": speaker, "speech_sample_rate": RATE})
            if r.status_code == 400:
                log.warning("Sarvam TTS %s/%s rejected: %s", model, speaker, r.text[:300])
                continue
            r.raise_for_status()
            wav = base64.b64decode(r.json()["audios"][0])
            with wave.open(io.BytesIO(wav)) as w:
                if w.getframerate() != RATE or w.getsampwidth() != 2 or w.getnchannels() != 1:
                    log.warning("Sarvam TTS returned %s Hz / %s ch; skipping", w.getframerate(), w.getnchannels())
                    return None
                return w.readframes(w.getnframes())
        except (httpx.HTTPError, KeyError, IndexError, ValueError, wave.Error) as e:
            log.warning("Sarvam TTS failed: %s", e)
            return None
    return None


def _gemini(text: str, lang: str) -> bytes | None:
    if not settings.llm_enabled:
        return None
    body = {
        "contents": [{"parts": [{"text": f"Read this aloud slowly and clearly, in a warm, friendly voice:\n{text}"}]}],
        "generationConfig": {"responseModalities": ["AUDIO"],
                             "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": settings.gemini_tts_voice}}}},
    }
    try:
        resp = llm.generate(body, timeout=settings.tts_timeout, models=settings.gemini_tts_models)
    except llm.GeminiUnavailable as e:
        log.warning("Gemini TTS unavailable: %s", e)
        return None
    for part in ((resp.get("candidates") or [{}])[0].get("content") or {}).get("parts", []):
        data = part.get("inlineData") or {}
        if data.get("data"):
            m = re.search(r"rate=(\d+)", data.get("mimeType", ""))
            if m and int(m.group(1)) != RATE:
                log.warning("Gemini TTS returned %s Hz; expected %s", m.group(1), RATE)
                return None
            return base64.b64decode(data["data"])
    return None


def _segment_pcm(text: str, lang: str) -> bytes | None:
    cache = _dir() / f"{_name('pcm', lang, text)}.pcm"
    if cache.exists():
        return cache.read_bytes()
    pcm = _sarvam(text, lang) or _gemini(text, lang)
    if pcm:
        cache.write_bytes(pcm)
    return pcm


# -------------------------------------------------------------- helpers ----

def _shorten(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(c) for c in "।.?!")
    return cut[: stop + 1] if stop > limit // 3 else cut.rsplit(" ", 1)[0] + "…"


def _mp3(pcm: bytes) -> bytes:
    import lameenc

    enc = lameenc.Encoder()
    enc.set_bit_rate(48)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(5)
    return bytes(enc.encode(pcm) + enc.flush())


def _cleanup() -> None:
    cutoff = time.time() - KEEP_SECONDS
    for p in _dir().iterdir():
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def warm(segments: list[str], lang: str, key: str) -> bool:
    """Synthesise fixed segments (questions, option lists) in the background, once per key, so live
    replies only need the short changing part. Only with Sarvam: it is fast and has no tight daily
    cap, unlike Gemini TTS on the free tier. Returns True if warming was started."""
    if not settings.sarvam_api_key or key in _warmed:
        return False
    _warmed.add(key)

    def run():
        for s in segments:
            s = _shorten(s, MAX_SEGMENT_CHARS)
            if s:
                _segment_pcm(s, lang)
        log.info("Voice cache warmed for %s (%d segments)", key, len(segments))

    _warm_pool.submit(run)
    return True


def synthesize(segments: list[str], lang: str) -> str | None:
    """Speak the segments as one MP3. Returns the media name (for /media/tts/<name>.mp3) or None."""
    if not available():
        return None
    parts, total = [], 0
    for s in segments:
        s = _shorten(s, MAX_SEGMENT_CHARS)
        if not s or total + len(s) > MAX_TOTAL_CHARS:
            continue
        parts.append(s)
        total += len(s)
    if not parts:
        return None
    name = _name("mp3", lang, *parts)
    if media_path(name):
        return name
    pcm = list(_pool.map(lambda s: _segment_pcm(s, lang), parts))  # segments in parallel
    if not all(pcm):
        return None
    try:
        audio = _mp3(PAUSE.join(pcm))
    except Exception as e:  # noqa: BLE001 - encoder problems must not break the chat
        log.warning("MP3 encoding failed: %s", e)
        return None
    _cleanup()
    (_dir() / f"{name}.mp3").write_bytes(audio)
    return name
