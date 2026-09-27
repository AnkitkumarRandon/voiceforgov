"""Public API used by the web / kiosk app and third-party integrations."""
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import catalog, db, govdata, interview, jobs, recommender, speech
from ..config import settings
from ..i18n import LANGS, SLOTS

router = APIRouter(prefix="/api", tags=["public"])


class StartReq(BaseModel):
    lang: str | None = None
    channel: str = "web"
    phone: str | None = None


class MessageReq(BaseModel):
    text: str = ""
    choice: list[str] | None = None


class ProfileReq(BaseModel):
    lang: str = "en"
    age: int | None = Field(default=None, ge=14, le=70)
    gender: str | None = None
    state: str | None = None
    district: str | None = None
    education: str | None = None
    family_occupation: str | None = None
    current_work: str | None = None
    interests: list[str] = []
    mobility: str | None = None
    constraint: str | None = None
    work_pref: str | None = None
    top_n: int = Field(default=5, ge=1, le=20)


class InterestReq(BaseModel):
    index: int = Field(ge=1)
    phone: str | None = Field(default=None, max_length=20)


@router.get("/meta")
def meta():
    return {
        "app": "AAJEEVIKA SAATHI",
        "languages": [{"code": k, **v} for k, v in LANGS.items()],
        "slots": SLOTS,
        "features": {"llm": settings.llm_enabled, "server_stt": speech.stt_available()},
        "courses": len(catalog.courses()),
    }


@router.post("/sessions")
def start_session(req: StartReq):
    return interview.start(req.channel, req.lang, phone=req.phone)


@router.post("/sessions/{sid}/messages")
def send_message(sid: str, req: MessageReq):
    try:
        return interview.handle(sid, req.text, req.choice)
    except KeyError:
        raise HTTPException(404, "session not found")


@router.get("/sessions/{sid}")
def get_session(sid: str):
    s = db.get_session(sid)
    if not s:
        raise HTTPException(404, "session not found")
    return {**s, "messages": db.session_messages(sid)}


@router.post("/sessions/{sid}/interest")
def register_interest(sid: str, req: InterestReq):
    s = db.get_session(sid)
    if not s or s["status"] != "completed":
        raise HTTPException(400, "interview not completed")
    r = interview.register_interest(s, req.index, req.phone)
    if not r:
        raise HTTPException(400, "invalid course index")
    return {"ok": True, "course_id": r["course_id"], "title": r["title"]}


@router.post("/recommend")
def recommend(req: ProfileReq):
    """Stateless recommendation for partner systems (e.g. state SC corporation portals)."""
    profile = req.model_dump(exclude={"top_n"})
    recs = jobs.attach(recommender.recommend(profile, req.top_n), profile)
    return {"recommendations": recs, "schemes": recommender.schemes_for(profile, recs)}


@router.get("/courses")
def list_courses(sector: str | None = None, max_level: int | None = None):
    cs = catalog.courses()
    if sector:
        cs = [c for c in cs if c["sector"] == sector]
    if max_level:
        cs = [c for c in cs if c["nsqf_level"] <= max_level]
    return cs


@router.get("/states")
def list_states(lang: str = "en"):
    return {o["key"]: o["label"] for o in catalog.state_options(lang)}


@router.get("/centres")
def list_centres(state: str | None = None, course_id: str | None = None):
    cs = catalog.centres()
    if state:
        cs = [c for c in cs if c["state"] == state]
    if course_id:
        cs = [c for c in cs if course_id in c["courses"]]
    return cs


@router.get("/jobs")
def list_jobs(state: str | None = None, course_id: str | None = None, district: str | None = None):
    """Open local job openings (posted by coordinators / partner employers)."""
    if course_id:
        return jobs.find(course_id, state, district, limit=50)
    return jobs.listing(state)


@router.get("/stats/placement")
def placement_stats(state: str | None = None):
    """PMKVY placement 2017-22 per state (pooled), from data.gov.in."""
    if state:
        return govdata.state_placement(state) or {}
    p = govdata.placement()
    return {"national": p["national"], "years": p.get("years"), "meta": p["meta"], "states": p["states"]}


@router.get("/schemes")
def list_schemes():
    return recommender.SCHEMES


@router.post("/speech/transcribe")
async def transcribe(file: UploadFile = File(...), lang: str | None = Form(None)):
    if not speech.stt_available():
        raise HTTPException(503, "server speech-to-text not configured")
    audio = await file.read()
    if len(audio) > 10 * 1024 * 1024:
        raise HTTPException(413, "audio too large")
    text = await run_in_threadpool(speech.transcribe, audio, file.content_type or "audio/webm", lang)
    return {"text": text or ""}
