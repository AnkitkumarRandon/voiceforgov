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
    assert res.status_code == 200 and "<Message>" not in res.text
    (to1, body1, media), (to2, body2, _) = twilio_env
    assert to1 == to2 == "whatsapp:+919900000009"
    assert body1 is None and media.startswith("https://saathi.example.org/media/tts/") and media.endswith(".mp3")
    assert body2 and "1." in body2  # the language menu as tappable numbers


def test_webhook_falls_back_to_text_when_tts_fails(client, twilio_env, monkeypatch):
    monkeypatch.setattr(llm, "generate", lambda *a, **k: (_ for _ in ()).throw(llm.GeminiUnavailable("quota")))
    client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000010", "Body": "hi"})
    assert len(twilio_env) == 1 and twilio_env[0][2] is None and "1." in twilio_env[0][1], twilio_env


def test_text_mode_keeps_twiml_reply(client, twilio_env, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_reply_mode", "text")
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000011", "Body": "hi"})
    assert "<Message>" in res.text and not twilio_env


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
    monkeypatch.setattr(tts, "synthesize", lambda *a, **k: threading.Event().wait(1) and "0" * 32)
    client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000013", "Body": "hi"})
    assert len(twilio_env) == 1 and twilio_env[0][2] is None and "1." in twilio_env[0][1], twilio_env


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


def test_twilio_rejecting_voice_note_still_sends_text(client, twilio_env, monkeypatch):
    import httpx

    sent = []

    def picky_send(to, body=None, media_url=None):
        if media_url:
            raise httpx.HTTPStatusError("400", request=httpx.Request("POST", "https://api.twilio.com"),
                                        response=httpx.Response(400))
        sent.append(body)

    monkeypatch.setattr(followups, "twilio_send", picky_send)
    client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000014", "Body": "hi"})
    assert len(sent) == 1 and "1." in sent[0]


def test_twilio_from_spaces_are_removed(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("TWILIO_FROM", "whatsapp: +1 415-523-8886")
    assert Settings().twilio_from == "whatsapp:+14155238886"
