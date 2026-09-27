"""Low-connectivity channels: IVR for feature phones, WhatsApp (text + voice notes), and a generic
JSON gateway for SMS/USSD/other WhatsApp BSPs. IVR and WhatsApp speak Twilio's webhook format
(TwiML); Exotel/Gupshup/Meta Cloud API can be bridged via the generic gateway.
"""
from xml.sax.saxutils import escape

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .. import db, followups, interview, speech
from ..config import settings
from ..i18n import LANGS, UI, t

router = APIRouter(tags=["channels"])

MAX_DTMF_OPTIONS = 9


def _twiml(body: str) -> Response:
    return Response(content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>',
                    media_type="application/xml")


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
async def ivr_incoming(request: Request):
    form = await request.form()
    call_id = form.get("CallSid") or db.new_id()
    reply = await run_in_threadpool(interview.start, "ivr", None, call_id, form.get("From"))
    return _ivr_render(reply)


@router.post("/ivr/gather")
async def ivr_gather(request: Request):
    form = await request.form()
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
            reply = await run_in_threadpool(interview.handle, session["id"], "")
        return _ivr_render(reply)
    reply = await run_in_threadpool(interview.handle, session["id"], text)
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


@router.post("/whatsapp/webhook")
async def whatsapp_webhook(request: Request):
    form = await request.form()
    sender = (form.get("From") or "").replace("whatsapp:", "")
    text = (form.get("Body") or "").strip()
    if int(form.get("NumMedia") or 0) > 0 and (form.get("MediaContentType0") or "").startswith("audio"):
        session = db.find_active_session("whatsapp", sender)
        media = await run_in_threadpool(speech.fetch_media, form.get("MediaUrl0"))
        if media:
            transcript = await run_in_threadpool(speech.transcribe, media[0], media[1], session and session.get("lang"))
            text = transcript or text
        if not text:
            msg = "Sorry, I could not understand the voice note. Please type your answer or send the option number."
            return _twiml(f"<Message>{escape(msg)}</Message>")
    reply = await run_in_threadpool(_converse, "whatsapp", sender, text)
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
