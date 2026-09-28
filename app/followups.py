"""Post-recommendation follow-up: confirmation + check-ins at 7, 30 and 90 days.

Reduces dropout and tracks placement. Messages are rendered in the beneficiary's language and
queued in the database. By default they are sent for free by a coordinator from their own phone
(the admin dashboard gives one-tap WhatsApp / SMS links with the text pre-filled). If Twilio is
configured (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM) they can be sent automatically.
Replies ("1", "2", ...) arriving on WhatsApp/SMS, or recorded by a coordinator after a call,
update the enrolment status and flag people who need help.
"""
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from . import catalog, db, jobs
from .config import settings
from .i18n import FOLLOWUP, t

log = logging.getLogger("aajeevika.followups")

SCHEDULE = [("confirm", 0), ("enrol_check", 7), ("training_check", 30), ("outcome_check", 90)]
CHECK_KINDS = ("enrol_check", "training_check", "outcome_check")

# reply digit -> (new enrolment status or None, needs coordinator attention)
REPLY_MAP = {
    "enrol_check": {"1": ("enrolled", False), "2": (None, True), "3": (None, True)},
    "training_check": {"1": ("in_training", False), "2": (None, True), "3": ("dropped", True)},
    "outcome_check": {"1": ("placed", False), "2": ("self_employed", False), "3": ("in_training", False),
                      "4": ("completed", True)},
}
REPLY_LABELS = {
    "enrol_check": {"1": "joined", "2": "not yet joined", "3": "needs help"},
    "training_check": {"1": "attending", "2": "facing problems", "3": "left training"},
    "outcome_check": {"1": "got a job", "2": "started own work", "3": "still training", "4": "looking for work"},
}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def phone_key(phone: str | None) -> str:
    """Last 10 digits - matches '+91 98xxxxxxx', '098xxxxxxx', 'whatsapp:+9198xxxxxxx'."""
    return re.sub(r"\D", "", phone or "")[-10:]


def schedule(beneficiary_id: str, enrollment_id: int, course_id: str, centre_id: str | None, lang: str,
             now: datetime | None = None) -> int:
    """Queue the follow-up series for an enrolment (idempotent)."""
    now = now or datetime.now(timezone.utc)
    course = catalog.course_index().get(course_id, {}).get("title", course_id)
    centre = next((c for c in catalog.centres() if c["id"] == centre_id and not c.get("illustrative")), None)
    with db.get_conn() as c:
        if c.execute("SELECT 1 FROM followups WHERE enrollment_id=?", (enrollment_id,)).fetchone():
            return 0
        rows = []
        for kind, days in SCHEDULE:
            # Only real (imported) centres are named; never send a sample centre or made-up number.
            msg = t(FOLLOWUP, kind, lang, course=course,
                    centre=(centre or {}).get("name") or t(FOLLOWUP, "nearest_centre", lang),
                    phone=(centre or {}).get("phone") or "")
            msg = msg.replace(" ()", "").replace("()", "")
            rows.append((beneficiary_id, enrollment_id, kind, _iso(now + timedelta(days=days)), msg, db.now()))
        c.executemany("INSERT INTO followups (beneficiary_id, enrollment_id, kind, due_at, message, created_at) "
                      "VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def links(phone: str | None, message: str) -> dict:
    p = phone_key(phone)
    if len(p) != 10:
        return {}
    return {"whatsapp": f"https://wa.me/91{p}?text={quote(message)}",
            "sms": f"sms:+91{p}?&body={quote(message)}",
            "call": f"tel:+91{p}"}


def listing(view: str = "due", now: datetime | None = None, limit: int = 300) -> list[dict]:
    now_s = _iso(now or datetime.now(timezone.utc))
    where = {
        "due": ("f.status='pending' AND f.due_at<=?", [now_s]),
        "upcoming": ("f.status='pending' AND f.due_at>?", [now_s]),
        "awaiting": ("f.status='sent' AND f.kind IN ('enrol_check','training_check','outcome_check')", []),
        "attention": ("f.needs_attention=1", []),
        "all": ("1=1", []),
    }[view]
    with db.get_conn() as c:
        rows = db.rows(c.execute(
            "SELECT f.*, b.name, b.phone, b.district, b.state, b.lang, e.course_id, e.status AS enrollment_status "
            "FROM followups f JOIN beneficiaries b ON b.id=f.beneficiary_id "
            f"LEFT JOIN enrollments e ON e.id=f.enrollment_id WHERE {where[0]} ORDER BY f.due_at LIMIT ?",
            where[1] + [limit]).fetchall())
    idx = catalog.course_index()
    for r in rows:
        r["course_title"] = idx.get(r.get("course_id") or "", {}).get("title", r.get("course_id"))
        r["links"] = links(r.get("phone"), r.get("message") or "")
        r["reply_options"] = REPLY_LABELS.get(r["kind"], {})
        # Placement support: how many open jobs fit this person's course where they live
        r["matching_jobs"] = jobs.count_for(r.get("course_id"), r.get("state"), r.get("district"))
    return rows


def counts(now: datetime | None = None) -> dict:
    now_s = _iso(now or datetime.now(timezone.utc))
    with db.get_conn() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        return {
            "due": q("SELECT COUNT(*) FROM followups WHERE status='pending' AND due_at<=?", now_s),
            "awaiting_reply": q("SELECT COUNT(*) FROM followups WHERE status='sent' AND kind!='confirm'"),
            "needs_attention": q("SELECT COUNT(*) FROM followups WHERE needs_attention=1"),
            "answered": q("SELECT COUNT(*) FROM followups WHERE status='answered'"),
        }


def mark_sent(fid: int, channel: str = "manual") -> dict | None:
    with db.get_conn() as c:
        c.execute("UPDATE followups SET status=CASE WHEN kind='confirm' THEN 'done' ELSE 'sent' END, "
                  "channel=?, sent_at=? WHERE id=? AND status='pending'", (channel, db.now(), fid))
        return db.row(c.execute("SELECT * FROM followups WHERE id=?", (fid,)).fetchone())


def record_reply(fid: int, answer: str, via: str = "reply") -> dict | None:
    """Apply a beneficiary's answer (from WhatsApp/SMS or a coordinator's phone call)."""
    digit = (re.search(r"[1-4]", answer or "") or [None])[0]
    with db.get_conn() as c:
        f = db.row(c.execute("SELECT * FROM followups WHERE id=?", (fid,)).fetchone())
    if not f or f["kind"] not in REPLY_MAP or digit not in REPLY_MAP[f["kind"]]:
        return None
    status, attention = REPLY_MAP[f["kind"]][digit]
    note = f"{REPLY_LABELS[f['kind']][digit]} ({via})"
    with db.get_conn() as c:
        c.execute("UPDATE followups SET status='answered', reply=?, answered_at=?, needs_attention=?, note=? WHERE id=?",
                  (digit, db.now(), int(attention), note, fid))
    if status and f.get("enrollment_id"):
        db.update_enrollment(f["enrollment_id"], {"status": status})
    if status in ("placed", "self_employed", "dropped"):
        # Outcome known: later check-ins in the series are no longer needed.
        with db.get_conn() as c:
            c.execute("UPDATE followups SET status='skipped' WHERE enrollment_id=? AND status='pending' AND kind!='confirm'",
                      (f["enrollment_id"],))
    return {**f, "reply": digit, "needs_attention": attention, "note": note, "new_status": status}


def resolve(fid: int, note: str | None = None) -> None:
    with db.get_conn() as c:
        c.execute("UPDATE followups SET needs_attention=0, note=COALESCE(?, note) WHERE id=?", (note, fid))


def awaiting_reply_for(phone: str) -> dict | None:
    """Most recent check-in sent to this phone number that has not been answered yet."""
    key = phone_key(phone)
    if len(key) != 10:
        return None
    with db.get_conn() as c:
        rows = db.rows(c.execute(
            "SELECT f.*, b.phone, b.lang FROM followups f JOIN beneficiaries b ON b.id=f.beneficiary_id "
            "WHERE f.status='sent' AND f.kind!='confirm' ORDER BY f.sent_at DESC").fetchall())
    return next((r for r in rows if phone_key(r["phone"]) == key), None)


def handle_incoming(phone: str, text: str) -> str | None:
    """If this message answers a pending check-in, record it and return the reply text; else None."""
    f = awaiting_reply_for(phone)
    if not f or not re.fullmatch(r"\s*[1-4]\s*", text or ""):
        return None
    res = record_reply(f["id"], text, via="reply")
    if not res:
        return None
    return t(FOLLOWUP, "help" if res["needs_attention"] else "thanks", f.get("lang") or "hi")


def twilio_ready() -> bool:
    return bool(settings.twilio_sid and settings.twilio_token and settings.twilio_from)


def twilio_send(to: str, body: str | None = None, media_url: str | None = None) -> None:
    """Send one SMS/WhatsApp message through Twilio's REST API. Raises httpx.HTTPError on failure."""
    data = {"From": settings.twilio_from, "To": to}
    if body:
        data["Body"] = body
    if media_url:
        data["MediaUrl"] = media_url
    r = httpx.post(f"https://api.twilio.com/2010-04-01/Accounts/{settings.twilio_sid}/Messages.json",
                   auth=(settings.twilio_sid, settings.twilio_token), timeout=20, data=data)
    if r.status_code >= 400:
        # Twilio explains the problem in JSON: {"code": 21606, "message": "...", "more_info": "..."}
        log.warning("Twilio rejected message from %s: %s", settings.twilio_from, r.text[:400])
    r.raise_for_status()


def send_due_via_twilio(now: datetime | None = None) -> dict:
    """Send all due messages through Twilio (SMS, or WhatsApp if TWILIO_FROM starts with 'whatsapp:')."""
    if not twilio_ready():
        return {"sent": 0, "failed": 0, "error": "Twilio not configured - use the WhatsApp/SMS buttons instead"}
    sent = failed = 0
    wa = settings.twilio_from.startswith("whatsapp:")
    for f in listing("due", now):
        p = phone_key(f.get("phone"))
        if len(p) != 10:
            continue
        to = f"{'whatsapp:' if wa else ''}+91{p}"
        try:
            twilio_send(to, f["message"])
            mark_sent(f["id"], "twilio-whatsapp" if wa else "twilio-sms")
            sent += 1
        except httpx.HTTPError as e:
            log.warning("Twilio send failed for follow-up %s: %s", f["id"], e)
            failed += 1
    return {"sent": sent, "failed": failed}
