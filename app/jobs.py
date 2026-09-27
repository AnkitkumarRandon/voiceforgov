"""Local job / livelihood openings posted by coordinators, SC corporations and partner employers.

Real openings the programme team controls (no scraping). Each opening lists the NSQF courses that
qualify for it, so recommendations can show "Jobs near you" and coordinators can match people who
finished training and are looking for work.
"""
import json
from datetime import date

from . import catalog, db

NCS_URL = "https://www.ncs.gov.in/"


def add(data: dict) -> dict:
    with db.get_conn() as c:
        cur = c.execute(
            "INSERT INTO jobs (title, employer, state, district, course_ids, mode, salary_min, salary_max, openings, "
            "contact_phone, apply_url, expires_on, source, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (data["title"], data.get("employer"), data["state"], (data.get("district") or "").strip().title() or None,
             json.dumps(data.get("course_ids") or []), data.get("mode") or "wage", data.get("salary_min"),
             data.get("salary_max"), data.get("openings"), data.get("contact_phone"), data.get("apply_url"),
             data.get("expires_on"), data.get("source") or "coordinator", db.now()))
        return db.row(c.execute("SELECT * FROM jobs WHERE id=?", (cur.lastrowid,)).fetchone())


def set_active(job_id: int, active: bool) -> None:
    with db.get_conn() as c:
        c.execute("UPDATE jobs SET active=? WHERE id=?", (int(active), job_id))


def _open_jobs(state: str | None = None) -> list[dict]:
    today = date.today().isoformat()
    sql, args = "SELECT * FROM jobs WHERE active=1 AND (expires_on IS NULL OR expires_on='' OR expires_on>=?)", [today]
    if state:
        sql += " AND state=?"
        args.append(state)
    with db.get_conn() as c:
        return db.rows(c.execute(sql + " ORDER BY created_at DESC", args).fetchall())


def listing(state: str | None = None, include_closed: bool = False) -> list[dict]:
    if not include_closed:
        items = _open_jobs(state)
    else:
        with db.get_conn() as c:
            sql, args = "SELECT * FROM jobs", []
            if state:
                sql += " WHERE state=?"
                args.append(state)
            items = db.rows(c.execute(sql + " ORDER BY created_at DESC", args).fetchall())
    idx = catalog.course_index()
    for j in items:
        j["course_titles"] = [idx.get(cid, {}).get("title", cid) for cid in j.get("course_ids") or []]
    return items


def find(course_id: str, state: str | None, district: str | None, limit: int = 3, pool: list[dict] | None = None) -> list[dict]:
    """Open jobs in the same state that this course qualifies for; same district first."""
    if not state:
        return []
    pool = pool if pool is not None else _open_jobs(state)
    d = (district or "").strip().lower()
    hits = [j for j in pool if course_id in (j.get("course_ids") or [])]
    hits.sort(key=lambda j: 0 if d and (j.get("district") or "").lower() == d else 1)
    return [{k: j.get(k) for k in ("id", "title", "employer", "district", "mode", "salary_min", "salary_max",
                                   "openings", "contact_phone", "apply_url", "expires_on")} for j in hits[:limit]]


def attach(recs: list[dict], profile: dict) -> list[dict]:
    """Add matching local openings to each recommendation (one DB query for all of them)."""
    pool = _open_jobs(profile.get("state")) if profile.get("state") else []
    for r in recs:
        r["jobs"] = find(r["course_id"], profile.get("state"), profile.get("district"), pool=pool)
    return recs


def count_for(course_id: str | None, state: str | None, district: str | None) -> int:
    if not course_id or not state:
        return 0
    return len(find(course_id, state, district, limit=1000))
