"""Administration & monitoring for district officials, SC corporations and the Ministry.

Covers the GIA implementation gaps: perspective planning (district training-need roadmap),
tracking of trained beneficiaries through to placement, and coordination across training
partners, employers, financial consultants and field coordinators.
"""
import csv
import io
import json
import secrets
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import catalog, db, followups, govdata, jobs
from ..config import settings

PLACED = ("placed", "self_employed")


def require_admin(x_admin_token: str | None = Header(None), authorization: str | None = Header(None)):
    token = x_admin_token or (authorization[7:] if authorization and authorization.lower().startswith("bearer ") else None)
    if not token or not secrets.compare_digest(token, settings.admin_token):
        raise HTTPException(401, "admin token required")


router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def stats(state: str | None = None):
    where, args = ("WHERE state=?", [state]) if state else ("", [])
    with db.get_conn() as c:
        bens = db.rows(c.execute(f"SELECT * FROM beneficiaries {where}", args).fetchall())
        ids = {b["id"] for b in bens}
        top_recs = [r for r in db.rows(c.execute("SELECT beneficiary_id, course_id FROM recommendations WHERE rank=1").fetchall())
                    if r["beneficiary_id"] in ids]
        enrolls = [e for e in db.rows(c.execute("SELECT * FROM enrollments").fetchall()) if e["beneficiary_id"] in ids]
        sessions = db.rows(c.execute("SELECT channel, status FROM sessions").fetchall())

    courses = catalog.course_index()
    funnel = Counter(e["status"] for e in enrolls)
    finished = sum(funnel[s] for s in ("completed", "placed", "self_employed", "dropped"))
    placed = sum(funnel[s] for s in PLACED)
    incomes = [e["monthly_income"] for e in enrolls if e["status"] in PLACED and e.get("monthly_income")]
    interest_counts = Counter(i for b in bens for i in (b.get("interests") or []))
    started = len(sessions)
    completed = sum(1 for s in sessions if s["status"] == "completed")
    return {
        "beneficiaries": len(bens),
        "sessions": {"started": started, "completed": completed,
                     "completion_rate": round(100 * completed / started, 1) if started else 0,
                     "by_channel": Counter(b["channel"] or "unknown" for b in bens)},
        "by_state": Counter(b["state"] or "unknown" for b in bens),
        "by_gender": Counter(b["gender"] or "unknown" for b in bens),
        "by_education": Counter(b["education"] or "unknown" for b in bens),
        "by_family_occupation": Counter(b["family_occupation"] or "unknown" for b in bens),
        "by_work_pref": Counter(b["work_pref"] or "unknown" for b in bens),
        "with_constraint": sum(1 for b in bens if b.get("constraint") not in (None, "none")),
        "top_interests": interest_counts.most_common(10),
        "top_recommended_courses": [(courses[cid]["title"] if cid in courses else cid, n)
                                    for cid, n in Counter(r["course_id"] for r in top_recs).most_common(10)],
        "top_recommended_sectors": Counter(courses[r["course_id"]]["sector"] for r in top_recs
                                           if r["course_id"] in courses).most_common(10),
        "funnel": {s: funnel.get(s, 0) for s in db.ENROLLMENT_STATUSES},
        "dropout_rate": round(100 * funnel["dropped"] / finished, 1) if finished else 0,
        "placement_rate": round(100 * placed / finished, 1) if finished else 0,
        "avg_monthly_income_after": round(sum(incomes) / len(incomes)) if incomes else 0,
        "followups": followups.counts(),
        "open_jobs": len(jobs.listing(state)),
        "benchmark": govdata.state_placement(state) if state else
                     {"rate": govdata.placement()["national"], "name": "India", "source": "data.gov.in",
                      "years": govdata.placement().get("years")},
    }


@router.get("/beneficiaries")
def list_beneficiaries(state: str | None = None, district: str | None = None, q: str | None = None,
                       limit: int = Query(50, le=500), offset: int = 0):
    sql, args = "SELECT * FROM beneficiaries WHERE 1=1", []
    if state:
        sql += " AND state=?"
        args.append(state)
    if district:
        sql += " AND lower(district)=lower(?)"
        args.append(district)
    if q:
        sql += " AND (name LIKE ? OR phone LIKE ? OR id LIKE ?)"
        args += [f"%{q}%"] * 3
    with db.get_conn() as c:
        total = c.execute(sql.replace("SELECT *", "SELECT COUNT(*)"), args).fetchone()[0]
        items = db.rows(c.execute(sql + " ORDER BY created_at DESC LIMIT ? OFFSET ?", args + [limit, offset]).fetchall())
        for b in items:
            top = c.execute("SELECT course_id FROM recommendations WHERE beneficiary_id=? AND rank=1", (b["id"],)).fetchone()
            b["top_course"] = catalog.course_index().get(top["course_id"], {}).get("title") if top else None
    return {"total": total, "items": items}


@router.get("/beneficiaries/{bid}")
def beneficiary_detail(bid: str):
    b = db.get_beneficiary(bid)
    if not b:
        raise HTTPException(404, "not found")
    with db.get_conn() as c:
        enrolls = db.rows(c.execute("SELECT * FROM enrollments WHERE beneficiary_id=?", (bid,)).fetchall())
        sess = db.rows(c.execute("SELECT id FROM sessions WHERE beneficiary_id=? ORDER BY created_at DESC LIMIT 1", (bid,)).fetchall())
    transcript = db.session_messages(sess[0]["id"]) if sess else []
    return {"beneficiary": b, "recommendations": db.get_recommendations(bid), "enrollments": enrolls, "transcript": transcript}


class BenUpdate(BaseModel):
    coordinator_id: str | None = None
    phone: str | None = None
    district: str | None = None


@router.patch("/beneficiaries/{bid}")
def update_beneficiary(bid: str, upd: BenUpdate):
    fields = {k: v for k, v in upd.model_dump().items() if v is not None}
    if not fields:
        raise HTTPException(400, "nothing to update")
    with db.get_conn() as c:
        cur = c.execute(f"UPDATE beneficiaries SET {', '.join(f'{k}=?' for k in fields)}, updated_at=? WHERE id=?",
                        list(fields.values()) + [db.now(), bid])
        if cur.rowcount == 0:
            raise HTTPException(404, "not found")
    return db.get_beneficiary(bid)


class EnrollReq(BaseModel):
    beneficiary_id: str
    course_id: str
    centre_id: str | None = None
    status: str = "enrolled"


class EnrollUpdate(BaseModel):
    status: str | None = None
    centre_id: str | None = None
    employer: str | None = None
    monthly_income: int | None = Field(default=None, ge=0)
    notes: str | None = None


@router.get("/enrollments")
def list_enrollments(status: str | None = None, limit: int = Query(200, le=1000)):
    sql, args = ("SELECT e.*, b.name, b.state, b.district, b.phone FROM enrollments e "
                 "JOIN beneficiaries b ON b.id=e.beneficiary_id"), []
    if status:
        sql += " WHERE e.status=?"
        args.append(status)
    with db.get_conn() as c:
        items = db.rows(c.execute(sql + " ORDER BY e.updated_at DESC LIMIT ?", args + [limit]).fetchall())
    idx = catalog.course_index()
    for e in items:
        e["course_title"] = idx.get(e["course_id"], {}).get("title", e["course_id"])
    return items


@router.post("/enrollments")
def create_enrollment(req: EnrollReq):
    if req.status not in db.ENROLLMENT_STATUSES:
        raise HTTPException(400, f"status must be one of {db.ENROLLMENT_STATUSES}")
    if not db.get_beneficiary(req.beneficiary_id):
        raise HTTPException(404, "beneficiary not found")
    if req.course_id not in catalog.course_index():
        raise HTTPException(400, "unknown course")
    e = db.add_enrollment(req.beneficiary_id, req.course_id, req.centre_id, req.status)
    return db.update_enrollment(e["id"], {"status": req.status})


@router.patch("/enrollments/{eid}")
def patch_enrollment(eid: int, upd: EnrollUpdate):
    if upd.status and upd.status not in db.ENROLLMENT_STATUSES:
        raise HTTPException(400, f"status must be one of {db.ENROLLMENT_STATUSES}")
    e = db.update_enrollment(eid, upd.model_dump())
    if not e:
        raise HTTPException(404, "not found")
    return e


class PartnerReq(BaseModel):
    kind: str
    name: str
    state: str | None = None
    district: str | None = None
    phone: str | None = None
    email: str | None = None
    sectors: list[str] = []
    capacity: int | None = None


@router.get("/partners")
def list_partners(kind: str | None = None, state: str | None = None):
    sql, args = "SELECT * FROM partners WHERE 1=1", []
    if kind:
        sql += " AND kind=?"
        args.append(kind)
    if state:
        sql += " AND state=?"
        args.append(state)
    with db.get_conn() as c:
        return db.rows(c.execute(sql + " ORDER BY created_at DESC", args).fetchall())


@router.post("/partners")
def create_partner(req: PartnerReq):
    if req.kind not in db.PARTNER_KINDS:
        raise HTTPException(400, f"kind must be one of {db.PARTNER_KINDS}")
    pid = db.new_id()
    with db.get_conn() as c:
        c.execute("INSERT INTO partners (id, kind, name, state, district, phone, email, sectors, capacity, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (pid, req.kind, req.name, req.state, req.district, req.phone, req.email,
                   json.dumps(req.sectors), req.capacity, db.now()))
        return db.row(c.execute("SELECT * FROM partners WHERE id=?", (pid,)).fetchone())


@router.delete("/partners/{pid}")
def delete_partner(pid: str):
    with db.get_conn() as c:
        c.execute("DELETE FROM partners WHERE id=?", (pid,))
    return {"ok": True}


@router.get("/perspective-plan")
def perspective_plan(state: str | None = None):
    """District-wise training-need roadmap: demand from beneficiaries' top recommendations vs
    seats available at training centres, so officials can plan batches and partners."""
    with db.get_conn() as c:
        sql = ("SELECT b.state, b.district, r.course_id FROM recommendations r "
               "JOIN beneficiaries b ON b.id=r.beneficiary_id WHERE r.rank<=2")
        args = []
        if state:
            sql += " AND b.state=?"
            args.append(state)
        recs = db.rows(c.execute(sql, args).fetchall())
    need: dict[tuple, Counter] = defaultdict(Counter)
    for r in recs:
        need[(r["state"] or "unknown", (r["district"] or "unspecified").title())][r["course_id"]] += 1
    idx = catalog.course_index()
    plan = []
    for (st, dist), counter in sorted(need.items()):
        centres = [c for c in catalog.centres() if c["state"] == st]
        rows_ = []
        for cid, n in counter.most_common():
            offering = [c for c in centres if cid in c["courses"]]
            rows_.append({
                "course_id": cid, "title": idx.get(cid, {}).get("title", cid),
                "sector": idx.get(cid, {}).get("sector"), "beneficiaries": n,
                "centres_in_state": len(offering),
                "suggested_batches": -(-n // 30),  # batches of 30
                "gap": "no training partner in state" if not offering else None,
            })
        plan.append({"state": st, "district": dist, "total_candidates": sum(counter.values()), "courses": rows_})
    return plan


@router.get("/export/beneficiaries.csv")
def export_csv(state: str | None = None):
    with db.get_conn() as c:
        sql, args = "SELECT * FROM beneficiaries", []
        if state:
            sql += " WHERE state=?"
            args.append(state)
        bens = db.rows(c.execute(sql, args).fetchall())
        tops = {r["beneficiary_id"]: r["course_id"] for r in
                db.rows(c.execute("SELECT beneficiary_id, course_id FROM recommendations WHERE rank=1").fetchall())}
    buf = io.StringIO()
    cols = ["id", "name", "phone", "age", "gender", "state", "district", "education", "family_occupation",
            "current_work", "interests", "mobility", "constraint", "work_pref", "lang", "channel", "top_course", "created_at"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for b in bens:
        b["interests"] = ";".join(b.get("interests") or [])
        b["top_course"] = tops.get(b["id"], "")
        w.writerow(b)
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=beneficiaries.csv"})


@router.get("/followups")
def list_followups(view: str = Query("due", pattern="^(due|upcoming|awaiting|attention|all)$")):
    return {"items": followups.listing(view), "counts": followups.counts(), "twilio": followups.twilio_ready()}


class FollowupReply(BaseModel):
    answer: str = Field(pattern="^[1-4]$")


@router.post("/followups/{fid}/sent")
def followup_sent(fid: int):
    f = followups.mark_sent(fid, "manual")
    if not f:
        raise HTTPException(404, "not found")
    return f


@router.post("/followups/{fid}/reply")
def followup_reply(fid: int, req: FollowupReply):
    """Coordinator records the answer given on a phone call."""
    r = followups.record_reply(fid, req.answer, via="coordinator call")
    if not r:
        raise HTTPException(400, "not a check-in or invalid answer")
    return r


@router.post("/followups/{fid}/resolve")
def followup_resolve(fid: int):
    followups.resolve(fid, "resolved by coordinator")
    return {"ok": True}


@router.post("/followups/send-due")
def followups_send_due():
    return followups.send_due_via_twilio()


class JobReq(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    employer: str | None = None
    state: str
    district: str | None = None
    course_ids: list[str] = []
    mode: str = Field(default="wage", pattern="^(wage|self|apprenticeship)$")
    salary_min: int | None = Field(default=None, ge=0)
    salary_max: int | None = Field(default=None, ge=0)
    openings: int | None = Field(default=None, ge=1)
    contact_phone: str | None = None
    apply_url: str | None = None
    expires_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.get("/jobs")
def admin_jobs(state: str | None = None, include_closed: bool = True):
    return jobs.listing(state, include_closed)


@router.post("/jobs")
def admin_add_job(req: JobReq):
    if req.state not in catalog.states():
        raise HTTPException(400, "unknown state")
    bad = [c for c in req.course_ids if c not in catalog.course_index()]
    if bad or not req.course_ids:
        raise HTTPException(400, f"choose at least one valid course (unknown: {bad})")
    return jobs.add(req.model_dump())


@router.post("/jobs/{job_id}/close")
def admin_close_job(job_id: int):
    jobs.set_active(job_id, False)
    return {"ok": True}


@router.get("/llm-status")
def llm_status():
    """Gemini key-rotation health: which keys are ready, cooling down after a limit, or disabled."""
    from .. import llm

    return {"enabled": settings.llm_enabled, "models": settings.gemini_models, "keys": llm.pool.status()}


@router.post("/seed-demo")
def seed_demo(n: int = Query(60, ge=1, le=500)):
    from ..demo import seed

    return {"created": seed(n)}
