"""SQLite persistence (zero-setup; swap for PostgreSQL by porting these few queries)."""
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS beneficiaries (
    id TEXT PRIMARY KEY,
    name TEXT, phone TEXT, age INTEGER, gender TEXT, state TEXT, district TEXT,
    education TEXT, family_occupation TEXT, current_work TEXT, interests TEXT,
    mobility TEXT, constraint_ TEXT, work_pref TEXT, lang TEXT, channel TEXT,
    coordinator_id TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    channel TEXT NOT NULL, channel_ref TEXT, lang TEXT,
    profile TEXT NOT NULL DEFAULT '{}', current_slot TEXT, status TEXT NOT NULL DEFAULT 'active',
    retries INTEGER NOT NULL DEFAULT 0, beneficiary_id TEXT, recommendations TEXT,
    created_at TEXT, updated_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_sessions_ref ON sessions(channel, channel_ref, status);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    beneficiary_id TEXT NOT NULL, course_id TEXT NOT NULL, rank INTEGER, score REAL,
    payload TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS enrollments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    beneficiary_id TEXT NOT NULL, course_id TEXT NOT NULL, centre_id TEXT,
    status TEXT NOT NULL DEFAULT 'interested',
    employer TEXT, monthly_income INTEGER, notes TEXT,
    created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    beneficiary_id TEXT NOT NULL, enrollment_id INTEGER, kind TEXT NOT NULL,
    due_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
    message TEXT, channel TEXT, sent_at TEXT, reply TEXT, answered_at TEXT,
    needs_attention INTEGER NOT NULL DEFAULT 0, note TEXT, created_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_followups_due ON followups(status, due_at);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, employer TEXT, state TEXT NOT NULL, district TEXT,
    course_ids TEXT NOT NULL DEFAULT '[]', mode TEXT NOT NULL DEFAULT 'wage',
    salary_min INTEGER, salary_max INTEGER, openings INTEGER, contact_phone TEXT, apply_url TEXT,
    expires_on TEXT, active INTEGER NOT NULL DEFAULT 1, source TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS partners (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL, name TEXT NOT NULL, state TEXT, district TEXT, phone TEXT, email TEXT,
    sectors TEXT, capacity INTEGER, created_at TEXT
);
"""

ENROLLMENT_STATUSES = ["interested", "counselled", "enrolled", "in_training", "completed", "dropped", "placed", "self_employed"]
PARTNER_KINDS = ["training_partner", "employer", "financial_consultant", "field_coordinator", "department"]

_lock = threading.Lock()
_initialised: set[str] = set()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(settings.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
        _initialised.add(settings.db_path)


@contextmanager
def get_conn():
    if settings.db_path not in _initialised:
        init_db()
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("profile", "interests", "recommendations", "payload", "sectors", "course_ids"):
        if k in d and isinstance(d[k], str) and d[k][:1] in "[{":
            d[k] = json.loads(d[k])
    if "constraint_" in d:
        d["constraint"] = d.pop("constraint_")
    return d


def rows(rs) -> list[dict]:
    return [row(r) for r in rs]


# ---- sessions -------------------------------------------------------------

def create_session(channel: str, lang: str | None, channel_ref: str | None = None) -> dict:
    sid = new_id()
    ts = now()
    with get_conn() as c:
        c.execute(
            "INSERT INTO sessions (id, channel, channel_ref, lang, profile, status, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)", (sid, channel, channel_ref, lang, json.dumps({}), "active", ts, ts))
    return get_session(sid)


def get_session(sid: str) -> dict | None:
    with get_conn() as c:
        return row(c.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone())


def find_active_session(channel: str, channel_ref: str) -> dict | None:
    with get_conn() as c:
        return row(c.execute(
            "SELECT * FROM sessions WHERE channel=? AND channel_ref=? AND status IN ('active','completed') "
            "ORDER BY updated_at DESC LIMIT 1", (channel, channel_ref)).fetchone())


def save_session(s: dict) -> None:
    with get_conn() as c:
        c.execute(
            "UPDATE sessions SET lang=?, profile=?, current_slot=?, status=?, retries=?, beneficiary_id=?, "
            "recommendations=?, updated_at=? WHERE id=?",
            (s.get("lang"), json.dumps(s.get("profile") or {}, ensure_ascii=False), s.get("current_slot"),
             s.get("status"), s.get("retries", 0), s.get("beneficiary_id"),
             json.dumps(s.get("recommendations"), ensure_ascii=False) if s.get("recommendations") is not None else None,
             now(), s["id"]))


def log_message(session_id: str, role: str, text: str) -> None:
    with get_conn() as c:
        c.execute("INSERT INTO messages (session_id, role, text, created_at) VALUES (?,?,?,?)",
                  (session_id, role, text, now()))


def session_messages(session_id: str) -> list[dict]:
    with get_conn() as c:
        return rows(c.execute("SELECT role, text, created_at FROM messages WHERE session_id=? ORDER BY id",
                              (session_id,)).fetchall())


# ---- beneficiaries --------------------------------------------------------

BEN_FIELDS = ["name", "phone", "age", "gender", "state", "district", "education", "family_occupation",
              "current_work", "interests", "mobility", "constraint", "work_pref", "lang", "channel"]


def upsert_beneficiary(profile: dict, bid: str | None = None) -> str:
    vals = {f: profile.get(f) for f in BEN_FIELDS}
    vals["interests"] = json.dumps(vals.get("interests") or [], ensure_ascii=False)
    ts = now()
    cols = [("constraint_" if f == "constraint" else f) for f in BEN_FIELDS]
    with get_conn() as c:
        if bid and c.execute("SELECT 1 FROM beneficiaries WHERE id=?", (bid,)).fetchone():
            sets = ", ".join(f"{col}=?" for col in cols)
            c.execute(f"UPDATE beneficiaries SET {sets}, updated_at=? WHERE id=?",
                      [vals[f] for f in BEN_FIELDS] + [ts, bid])
            return bid
        bid = bid or new_id()
        c.execute(f"INSERT INTO beneficiaries (id, {', '.join(cols)}, created_at, updated_at) "
                  f"VALUES (?, {', '.join('?' * len(cols))}, ?, ?)",
                  [bid] + [vals[f] for f in BEN_FIELDS] + [ts, ts])
    return bid


def get_beneficiary(bid: str) -> dict | None:
    with get_conn() as c:
        return row(c.execute("SELECT * FROM beneficiaries WHERE id=?", (bid,)).fetchone())


def save_recommendations(bid: str, recs: list[dict]) -> None:
    ts = now()
    with get_conn() as c:
        c.execute("DELETE FROM recommendations WHERE beneficiary_id=?", (bid,))
        c.executemany(
            "INSERT INTO recommendations (beneficiary_id, course_id, rank, score, payload, created_at) VALUES (?,?,?,?,?,?)",
            [(bid, r["course_id"], i + 1, r["score"], json.dumps(r, ensure_ascii=False), ts) for i, r in enumerate(recs)])


def get_recommendations(bid: str) -> list[dict]:
    with get_conn() as c:
        return [r["payload"] for r in rows(c.execute(
            "SELECT payload FROM recommendations WHERE beneficiary_id=? ORDER BY rank", (bid,)).fetchall())]


# ---- enrollments ----------------------------------------------------------

def add_enrollment(bid: str, course_id: str, centre_id: str | None = None, status: str = "interested") -> dict:
    ts = now()
    with get_conn() as c:
        existing = c.execute("SELECT id FROM enrollments WHERE beneficiary_id=? AND course_id=?", (bid, course_id)).fetchone()
        if existing:
            eid = existing["id"]
        else:
            cur = c.execute(
                "INSERT INTO enrollments (beneficiary_id, course_id, centre_id, status, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)", (bid, course_id, centre_id, status, ts, ts))
            eid = cur.lastrowid
        return row(c.execute("SELECT * FROM enrollments WHERE id=?", (eid,)).fetchone())


def update_enrollment(eid: int, fields: dict) -> dict | None:
    allowed = {k: v for k, v in fields.items() if k in ("status", "centre_id", "employer", "monthly_income", "notes") and v is not None}
    with get_conn() as c:
        if allowed:
            sets = ", ".join(f"{k}=?" for k in allowed)
            c.execute(f"UPDATE enrollments SET {sets}, updated_at=? WHERE id=?", list(allowed.values()) + [now(), eid])
        return row(c.execute("SELECT * FROM enrollments WHERE id=?", (eid,)).fetchone())
