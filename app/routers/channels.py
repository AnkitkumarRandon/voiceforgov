"""Low-connectivity channels: IVR for feature phones, WhatsApp (text + voice notes), and a generic
JSON gateway for SMS/USSD/other WhatsApp BSPs. IVR and WhatsApp speak Twilio's webhook format
(TwiML); Exotel/Gupshup/Meta Cloud API can be bridged via the generic gateway.
"""
import base64
import hashlib
import hmac
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from xml.sax.saxutils import escape

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .. import db, followups, interview, llm, speech, tts
from ..config import settings
from ..i18n import LANGS, UI, t

router = APIRouter(tags=["channels"])
log = logging.getLogger("aajeevika.channels")
# Twilio waits ~15 s for a webhook answer. Gemini (understanding, speech-to-text) must be done by
# THINK_BUDGET seconds after the request arrived; the rest is left for the voice note.
THINK_BUDGET = 6.0
VOICE_DEADLINE_MAX = 13.5
_voice_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="voice")

MAX_DTMF_OPTIONS = 9


def _twiml(body: str) -> Response:
    return Response(content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>',
                    media_type="application/xml")


def twilio_signature(url: str, params: dict, token: str) -> str:
    """Twilio's X-Twilio-Signature: base64(HMAC-SHA1(token, url + sorted(key+value)))."""
    data = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()).decode()


async def _form_checked(request: Request) -> dict:
    """Parse the webhook form and, when a Twilio auth token is configured, verify the signature."""
    form = dict(await request.form())
    if settings.twilio_validate:
        if settings.public_base_url:
            url = settings.public_base_url + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        else:
            proto = request.headers.get("x-forwarded-proto", request.url.scheme)
            url = str(request.url.replace(scheme=proto))
        expected = twilio_signature(url, form, settings.twilio_token)
        if not hmac.compare_digest(expected, request.headers.get("x-twilio-signature", "")):
            raise HTTPException(403, "invalid Twilio signature")
    return form


def _url(path: str) -> str:
    return f"{settings.public_base_url}{path}" if settings.public_base_url else path


# ---------------------------------------------------------------- IVR ----

def _say(text: str, bcp47: str) -> str:
    return f'<Say language="{bcp47}" voice="Google.{bcp47}-Standard-A">{escape(text)}</Say>'


def _ivr_render(reply: dict) -> Response:
    bcp = reply["bcp47"]
    lang = reply["lang"]
    q = reply.get("question")
    parts = []
    if q and q["slot"] == "_lang":
        # Each language announces itself in its own language.
        menu = "".join(_say(t(UI, "press", code, d=i + 1, label=meta["name"]), meta["bcp47"])
                       for i, (code, meta) in enumerate(LANGS.items()))
        parts.append(f'<Gather input="dtmf speech" numDigits="1" timeout="6" action="{_url("/ivr/gather")}" method="POST">'
                     f'{_say("Namaste. Aajeevika Saathi.", "hi-IN")}{menu}</Gather>')
        parts.append(f'<Redirect method="POST">{_url("/ivr/gather")}</Redirect>')
        return _twiml("".join(parts))

    speech_text = "".join(_say(m, bcp) for m in reply["messages"])
    if q:
        opts = q.get("options") or []
        if opts:
            menu = "".join(_say(t(UI, "press", lang, d=i + 1, label=o["label"]), bcp)
                           for i, o in enumerate(opts[:MAX_DTMF_OPTIONS]))
            gather_attrs = 'numDigits="1"'
        else:
            menu = _say(t(UI, "say_answer", lang), bcp)
            gather_attrs = 'finishOnKey="#"'  # age can be keyed in, e.g. 2 4 #
        if q.get("optional"):
            menu += _say(t(UI, "press", lang, d=0, label=t(UI, "skip", lang)), bcp)
        parts.append(f'<Gather input="dtmf speech" language="{bcp}" {gather_attrs} timeout="8" speechTimeout="auto" '
                     f'action="{_url("/ivr/gather")}" method="POST">{speech_text}{menu}</Gather>')
        parts.append(f'<Redirect method="POST">{_url("/ivr/gather")}</Redirect>')
    elif reply.get("registered"):
        parts.append(speech_text + "<Hangup/>")
    else:
        parts.append(f'<Gather input="dtmf" numDigits="1" timeout="10" action="{_url("/ivr/gather")}" method="POST">'
                     f'{speech_text}</Gather>{_say(t(UI, "goodbye", lang), bcp)}<Hangup/>')
    return _twiml("".join(parts))


@router.post("/ivr/voice")
async def ivr_incoming(request: Request, form: dict = Depends(_form_checked)):
    call_id = form.get("CallSid") or db.new_id()
    reply = await run_in_threadpool(interview.start, "ivr", None, call_id, form.get("From"))
    return _ivr_render(reply)


@router.post("/ivr/gather")
async def ivr_gather(request: Request, form: dict = Depends(_form_checked)):
    call_id = form.get("CallSid", "")
    session = db.find_active_session("ivr", call_id)
    if not session:
        reply = await run_in_threadpool(interview.start, "ivr", None, call_id, form.get("From"))
        return _ivr_render(reply)
    digits = (form.get("Digits") or "").strip()
    said = (form.get("SpeechResult") or "").strip()
    text = digits or said
    if not text:  # timeout: repeat the current question
        q_slot = session.get("current_slot")
        if q_slot and q_slot != "_lang":
            q = interview.question_payload(q_slot, session["lang"])
            reply = interview._reply(session, [q["text"]], q)
        elif q_slot == "_lang":
            reply = interview._reply(session, [], {"slot": "_lang", "type": "choice", "options": [], "text": ""})
        else:
            reply = await run_in_threadpool(llm.run_with_deadline, time.monotonic() + 10, interview.handle, session["id"], "")
        return _ivr_render(reply)
    reply = await run_in_threadpool(llm.run_with_deadline, time.monotonic() + 10, interview.handle, session["id"], text)
    return _ivr_render(reply)


# ------------------------------------------------------------ WhatsApp ----

def render_text(reply: dict) -> str:
    """Plain-text rendering for WhatsApp/SMS: messages + numbered options."""
    out = list(reply["messages"])
    q = reply.get("question")
    if q and q.get("options") and q["slot"] != "_lang":
        out.append("\n".join(f"{i + 1}. {o['label']}" for i, o in enumerate(q["options"])))
        if q.get("optional"):
            out.append(f"0. {t(UI, 'skip', reply['lang'])}")
    elif q and q["slot"] == "_lang" and not any("1." in m for m in reply["messages"]):
        out.append("\n".join(f"{i + 1}. {o['label']}" for i, o in enumerate(q["options"])))
    return "\n\n".join(out)


def _converse(channel: str, sender: str, text: str) -> dict:
    session = db.find_active_session(channel, sender)
    # A "1".."4" reply to a follow-up check-in updates the enrolment - unless an interview is in progress.
    if not session or session["status"] != "active":
        answer = followups.handle_incoming(sender, text)
        if answer:
            return {"messages": [answer], "question": None, "lang": "hi", "session_id": None, "done": True}
    if not session:
        return interview.start(channel, None, sender, sender)
    return interview.handle(session["id"], text)


def _options_text(reply: dict) -> str:
    q = reply.get("question")
    if not q or not q.get("options"):
        return ""
    lines = [f"{i + 1}. {o['label']}" for i, o in enumerate(q["options"])]
    if q.get("optional") and q["slot"] != "_lang":
        lines.append(f"0. {t(UI, 'skip', reply['lang'])}")
    return "\n".join(lines)


def _spoken_segments(reply: dict) -> list[str]:
    """What the voice note says: every message, then the options read out as a list."""
    segs = [m for m in reply["messages"] if m.strip()]
    q = reply.get("question")
    listed = q and q["slot"] == "_lang" and any("1." in m for m in reply["messages"])
    if q and q.get("options") and not listed:
        segs.append(_spoken_options(q, reply["lang"]))
    return segs


def _spoken_options(q: dict, lang: str) -> str:
    opts = [f"{i + 1}, {o['label']}." for i, o in enumerate(q["options"])]
    if q.get("optional") and q["slot"] != "_lang":
        opts.append(f"0, {t(UI, 'skip', lang)}.")
    return " ".join(opts)


def warm_voice(lang: str) -> None:
    """Once a language is known, prepare the voice for all its fixed questions and option lists."""
    if not lang or lang not in LANGS:
        return
    segs = list(UI["ack"].get(lang, []))  # short standard acknowledgements, used on most turns
    for slot in interview.SLOT_SPEC:
        q = interview.question_payload(slot, lang)
        segs.append(q["text"])
        if q["options"]:
            segs.append(_spoken_options(q, lang))
    tts.warm(segs, lang, key=f"questions:{lang}")


def voice_replies_on() -> bool:
    return (settings.whatsapp_reply_mode in ("voice", "voice+text", "voice-only") and bool(settings.public_base_url)
            and tts.available())


def _voice_twiml(reply: dict, deadline: float) -> str | None:
    """Speak the reply and return TwiML with the voice note plus the text the listener needs, or None
    when the audio is not ready before the deadline. Twilio waits ~15 s for the webhook, and replying
    in the webhook (not via the REST API) also works on trial accounts, which may not send media."""
    job = _voice_pool.submit(tts.synthesize, _spoken_segments(reply), reply.get("lang") or "hi")
    try:
        name = job.result(timeout=max(1.0, deadline - time.monotonic()))
    except FutureTimeout:
        # Synthesis keeps running: the audio is cached, so this question is instant next time.
        log.warning("Voice note not ready in time; replying with text")
        return None
    if not name:
        return None
    url = f"{settings.public_base_url}/media/tts/{name}.mp3"
    mode = settings.whatsapp_reply_mode
    if mode == "voice+text" or reply.get("done"):
        text = render_text(reply)  # final results: centre names and phone numbers must be readable
    elif mode == "voice-only":
        text = ""  # one message per turn: halves usage of the Twilio trial's daily WhatsApp limit
    else:
        text = _options_text(reply)
    out = f"<Message><Media>{escape(url)}</Media></Message>"
    if text:
        out += f"<Message>{escape(text)}</Message>"
    return out


@router.get("/media/tts/{fname}", include_in_schema=False)
def tts_media(fname: str):
    path = tts.media_path(fname.removesuffix(".mp3"))
    if not path:
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/mpeg")


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(request: Request, form: dict = Depends(_form_checked)):
    started = time.monotonic()
    raw_from = form.get("From") or ""
    sender = raw_from.replace("whatsapp:", "")
    text = (form.get("Body") or "").strip()
    if int(form.get("NumMedia") or 0) > 0 and (form.get("MediaContentType0") or "").startswith("audio"):
        session = db.find_active_session("whatsapp", sender)
        media = await run_in_threadpool(speech.fetch_media, form.get("MediaUrl0"))
        if media:
            transcript = await run_in_threadpool(llm.run_with_deadline, started + THINK_BUDGET, speech.transcribe,
                                                 media[0], media[1], session and session.get("lang"))
            text = transcript or text
        if not text:
            msg = "Sorry, I could not understand the voice note. Please type your answer or send the option number."
            return _twiml(f"<Message>{escape(msg)}</Message>")
    reply = await run_in_threadpool(llm.run_with_deadline, started + THINK_BUDGET, _converse, "whatsapp", sender, text)
    if voice_replies_on() and raw_from.startswith("whatsapp:"):
        warm_voice(reply.get("lang") if reply.get("question") and reply["question"]["slot"] != "_lang" else None)
        voice = await run_in_threadpool(_voice_twiml, reply, started + min(settings.voice_wait, VOICE_DEADLINE_MAX))
        if voice:
            log.info("WhatsApp voice reply to ...%s in %.1fs", raw_from[-4:], time.monotonic() - started)
            return _twiml(voice)
    return _twiml(f"<Message>{escape(render_text(reply))}</Message>")


class GatewayMsg(BaseModel):
    sender: str
    text: str = ""


@router.post("/api/channels/{channel}/message")
def gateway(channel: str, msg: GatewayMsg):
    """Generic JSON bridge for SMS / USSD / other WhatsApp providers."""
    channel = channel if channel in ("sms", "ussd", "whatsapp", "kiosk", "partner") else "partner"
    reply = _converse(channel, msg.sender, msg.text)
    return {"reply": render_text(reply), "done": reply.get("done", False), "session_id": reply["session_id"]}


@router.post("/api/admin/ivr/call-me", tags=["admin"])
async def ivr_call_me(request: Request):
    """IVR demo: Twilio calls the given number and runs the voice interview (works on trial accounts
    for verified numbers). Needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_VOICE_FROM, PUBLIC_BASE_URL."""
    from .admin import require_admin

    require_admin(request.headers.get("x-admin-token"), request.headers.get("authorization"))
    body = await request.json()
    to = "".join(ch for ch in str(body.get("to", "")) if ch.isdigit() or ch == "+")
    if len(to.lstrip("+")) == 10:
        to = "+91" + to
    missing = [k for k, v in {"TWILIO_ACCOUNT_SID": settings.twilio_sid, "TWILIO_AUTH_TOKEN": settings.twilio_token,
                              "TWILIO_VOICE_FROM": settings.twilio_voice_from, "PUBLIC_BASE_URL": settings.public_base_url}.items() if not v]
    if missing:
        raise HTTPException(400, f"not configured: {', '.join(missing)}")
    if not to.startswith("+") or len(to) < 11:
        raise HTTPException(400, "give a phone number like +91XXXXXXXXXX")
    try:
        r = await run_in_threadpool(lambda: httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_sid}/Calls.json",
            auth=(settings.twilio_sid, settings.twilio_token), timeout=20,
            data={"To": to, "From": settings.twilio_voice_from, "Url": f"{settings.public_base_url}/ivr/voice"}))
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Twilio unreachable: {e}")
    if r.status_code >= 300:
        raise HTTPException(502, f"Twilio error: {r.json().get('message', r.text[:200])}")
    return {"ok": True, "call_sid": r.json().get("sid"), "to": to}
