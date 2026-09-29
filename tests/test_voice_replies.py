"""WhatsApp voice-note replies (TTS -> MP3 -> Twilio media) and Gemini voice-note transcription."""
import base64

import pytest

from app import followups, llm, speech, tts
from app.config import settings
from app.routers import channels

PCM = b"\x10\x00" * 2400  # 0.1 s of 24 kHz mono audio


@pytest.fixture
def tts_env(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "tts_dir", str(tmp_path / "tts"))
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "llm_enabled", True)
    calls = []

    def fake_generate(body, timeout=20.0, models=None):
        calls.append(body)
        return {"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(PCM).decode()}}]}}]}

    monkeypatch.setattr(llm, "generate", fake_generate)
    return calls


def test_synthesize_makes_mp3_and_caches_segments(tts_env):
    name = tts.synthesize(["नमस्ते!", "आपका नाम क्या है?"], "hi")
    assert name and tts.media_path(name).read_bytes()[:2] in (b"ID", b"\xff\xfb", b"\xff\xf3", b"\xff\xe3")
    assert len(tts_env) == 2
    # A new greeting with the same question: only the changed segment is synthesised.
    tts.synthesize(["धन्यवाद!", "आपका नाम क्या है?"], "hi")
    assert len(tts_env) == 3
    # The exact same reply again is served from the MP3 cache.
    assert tts.synthesize(["धन्यवाद!", "आपका नाम क्या है?"], "hi")
    assert len(tts_env) == 3


def test_media_route_rejects_bad_names(client, tts_env):
    name = tts.synthesize(["Hello"], "en")
    ok = client.get(f"/media/tts/{name}.mp3")
    assert ok.status_code == 200 and ok.headers["content-type"] == "audio/mpeg"
    assert client.get("/media/tts/..%2Fsecret.mp3").status_code == 404
    assert client.get("/media/tts/" + "0" * 32 + ".mp3").status_code == 404


@pytest.fixture
def twilio_env(tts_env, monkeypatch):
    monkeypatch.setattr(settings, "twilio_sid", "AC123")
    monkeypatch.setattr(settings, "twilio_token", "tok")
    monkeypatch.setattr(settings, "twilio_validate", False)
    monkeypatch.setattr(settings, "twilio_from", "whatsapp:+14155238886")
    monkeypatch.setattr(settings, "public_base_url", "https://saathi.example.org")
    monkeypatch.setattr(settings, "whatsapp_reply_mode", "voice")
    monkeypatch.setattr(channels.time, "sleep", lambda s: None)
    # The interview itself must not call Gemini in tests; only TTS is faked.
    monkeypatch.setattr(llm, "extract", lambda *a, **k: {})
    sent = []
    monkeypatch.setattr(followups, "twilio_send", lambda to, body=None, media_url=None: sent.append((to, body, media_url)))
    return sent


def test_webhook_replies_with_voice_note_then_options(client, twilio_env):
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000009", "Body": "hi"})
    assert res.status_code == 200 and not twilio_env  # answered in TwiML, no REST sends (trial-safe)
    assert "<Media>https://saathi.example.org/media/tts/" in res.text and ".mp3</Media>" in res.text
    assert res.text.index("<Media>") < res.text.index("1. English")  # voice note first, then tappable numbers


def test_webhook_falls_back_to_text_when_tts_fails(client, twilio_env, monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda *a, **k: (_ for _ in ()).throw(llm.GeminiUnavailable("quota")))
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000010", "Body": "hi"})
    assert "<Media>" not in res.text and "1. English" in res.text


def test_text_mode_keeps_twiml_reply(client, twilio_env, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_reply_mode", "text")
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000011", "Body": "hi"})
    assert "<Message>" in res.text and "<Media>" not in res.text


def test_gemini_transcribes_voice_note(monkeypatch):
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "llm_enabled", True)
    seen = {}

    def fake_generate(body, timeout=20.0, models=None):
        seen["mime"] = body["contents"][0]["parts"][0]["inlineData"]["mimeType"]
        return {"candidates": [{"content": {"parts": [{"text": "मेरा नाम सुनीता है"}]}}]}

    monkeypatch.setattr(llm, "generate", fake_generate)
    assert speech.transcribe(b"OggS...", "audio/ogg; codecs=opus", "hi") == "मेरा नाम सुनीता है"
    assert seen["mime"] == "audio/ogg"


def test_language_menu_is_spoken_once(client, twilio_env):
    from app.routers.channels import _converse, _spoken_segments

    segs = _spoken_segments(_converse("whatsapp", "+919900000012", "hi"))
    assert sum(s.count("English") for s in segs) == 1


def test_slow_voice_falls_back_to_text(client, twilio_env, monkeypatch):
    import threading

    monkeypatch.setattr(settings, "voice_wait", 0.2)
    # time.sleep is stubbed by the fixture, so block on an Event instead.
    monkeypatch.setattr(tts, "synthesize", lambda *a, **k: threading.Event().wait(1.5) or "0" * 32)
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000013", "Body": "hi"})
    assert "<Media>" not in res.text and "1. English" in res.text


def test_sarvam_falls_back_to_v2_speaker_on_400(tts_env, monkeypatch):
    import io
    import wave

    import httpx

    monkeypatch.setattr(settings, "sarvam_api_key", "sk")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000), w.writeframes(PCM)
    tried = []

    def fake_post(url, **kw):
        tried.append((kw["json"]["model"], kw["json"]["speaker"]))
        req = httpx.Request("POST", url)
        if len(tried) == 1:
            return httpx.Response(400, json={"error": {"message": "speaker not valid"}}, request=req)
        return httpx.Response(200, json={"audios": [base64.b64encode(buf.getvalue()).decode()]}, request=req)

    monkeypatch.setattr(tts.httpx, "post", fake_post)
    assert tts._sarvam("नमस्ते", "hi") == PCM
    assert tried == [("bulbul:v3", "priya"), ("bulbul:v2", "anushka")]


def test_twilio_from_spaces_are_removed(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("TWILIO_FROM", "whatsapp: +1 415-523-8886")
    assert Settings().twilio_from == "whatsapp:+14155238886"


def test_prewarmed_segments_match_live_replies(client, twilio_env, monkeypatch):
    """Warming must produce exactly the texts later replies speak, or the cache is never hit."""
    warmed = {}
    monkeypatch.setattr(tts, "warm", lambda segs, lang, key: warmed.setdefault(key, [tts._shorten(s, tts.MAX_SEGMENT_CHARS) for s in segs]))
    from app.routers.channels import _converse, _spoken_segments, warm_voice

    phone = "+919900000015"
    _converse("whatsapp", phone, "hi")
    reply = _converse("whatsapp", phone, "2")  # Hindi
    warm_voice("hi")
    live = [tts._shorten(s, tts.MAX_SEGMENT_CHARS) for s in _spoken_segments(reply)]
    fixed = set(warmed["questions:hi"])
    assert live and live[-1] in fixed  # the question (or its options) is ready in advance
    _converse("whatsapp", phone, "सुनीता")
    reply = _converse("whatsapp", phone, "24")  # rule-based ack + gender question + its options
    live = [tts._shorten(s, tts.MAX_SEGMENT_CHARS) for s in _spoken_segments(reply)]
    assert len(live) == 3 and all(s in fixed for s in live)  # nothing left to synthesise live


def test_warm_runs_once_per_language_and_only_with_sarvam(tts_env, monkeypatch):
    monkeypatch.setattr(tts, "_warmed", set())
    assert tts.warm(["a"], "hi", "questions:hi") is False  # no Sarvam key: don't spend Gemini quota
    monkeypatch.setattr(settings, "sarvam_api_key", "sk")
    monkeypatch.setattr(tts, "_segment_pcm", lambda s, lang: PCM)
    assert tts.warm(["a"], "hi", "questions:hi") is True
    assert tts.warm(["a"], "hi", "questions:hi") is False


def test_voice_only_mode_sends_one_message_per_turn(client, twilio_env, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_reply_mode", "voice-only")
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000016", "Body": "hi"})
    assert res.text.count("<Message>") == 1 and "<Media>" in res.text
