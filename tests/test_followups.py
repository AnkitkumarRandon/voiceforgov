import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from app import db, followups, llm, recommender
from app.config import settings
from tests.conftest import ADMIN
from tests.test_api import run_interview

PHONE = "+91 98765 43210"


def finish_and_pick(client, phone=PHONE):
    sid, r = run_interview(client)
    ok = client.post(f"/api/sessions/{sid}/interest", json={"index": 1, "phone": phone}).json()
    return sid, r, ok


def test_interest_schedules_series_in_users_language(client):
    _, r, _ = finish_and_pick(client)
    items = followups.listing("all")
    assert [f["kind"] for f in items] == ["confirm", "enrol_check", "training_check", "outcome_check"]
    assert items[0]["phone"] == PHONE and "wa.me/919876543210" in items[0]["links"]["whatsapp"]
    assert r["recommendations"][0]["title"] in items[0]["message"]
    # Only the confirmation is due now; check-ins are due at +7/+30/+90 days.
    assert [f["kind"] for f in followups.listing("due")] == ["confirm"]
    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert [f["kind"] for f in followups.listing("due", now=later)] == ["confirm", "enrol_check", "training_check"]


def test_sample_centre_never_named_in_message(client):
    finish_and_pick(client)
    msg = followups.listing("all")[0]["message"]
    assert "PM-AJAY Skill Centre" not in msg and "()" not in msg


def test_whatsapp_reply_updates_enrolment(client):
    finish_and_pick(client)
    check = next(f for f in followups.listing("all") if f["kind"] == "training_check")
    followups.mark_sent(check["id"])
    res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919876543210", "Body": "3"})
    text = ET.fromstring(res.text).find("Message").text
    assert "coordinator" in text.lower()                  # English user -> help message
    with db.get_conn() as c:
        assert c.execute("SELECT status FROM enrollments").fetchone()[0] == "dropped"
    att = followups.listing("attention")
    assert len(att) == 1 and att[0]["note"].startswith("left training")
    # Remaining check-ins are cancelled once the outcome is known.
    assert all(f["status"] != "pending" or f["kind"] == "confirm" for f in followups.listing("all"))


def test_coordinator_records_outcome_via_admin(client):
    finish_and_pick(client)
    f = next(x for x in client.get("/api/admin/followups?view=all", headers=ADMIN).json()["items"] if x["kind"] == "outcome_check")
    r = client.post(f"/api/admin/followups/{f['id']}/reply", headers=ADMIN, json={"answer": "1"}).json()
    assert r["new_status"] == "placed"
    assert client.post(f"/api/admin/followups/{f['id']}/reply", headers=ADMIN, json={"answer": "9"}).status_code == 422
    s = client.get("/api/admin/stats", headers=ADMIN).json()
    assert s["funnel"]["placed"] == 1 and s["followups"]["answered"] == 1
    c = client.post(f"/api/admin/followups/{followups.listing('due')[0]['id']}/sent", headers=ADMIN).json()
    assert c["status"] == "done"


def test_reply_digits_do_not_hijack_an_active_interview(client):
    finish_and_pick(client)
    check = next(f for f in followups.listing("all") if f["kind"] == "enrol_check")
    followups.mark_sent(check["id"])
    # The same person starts a new WhatsApp interview; "2" must answer the language menu, not the check-in.
    client.post("/whatsapp/webhook", data={"From": "whatsapp:+919876543210", "Body": "hello"})
    client.post("/whatsapp/webhook", data={"From": "whatsapp:+919876543210", "Body": "2"})
    assert followups.listing("awaiting")  # still unanswered


def test_twilio_not_configured_is_explained(client):
    r = client.post("/api/admin/followups/send-due", headers=ADMIN).json()
    assert r["sent"] == 0 and "Twilio not configured" in r["error"]


BASE = dict(lang="en", age=30, gender="female", state="uttar_pradesh", district="Agra", education="middle",
            family_occupation="agri_labour", current_work="homemaker", interests=["dairy", "tailoring"],
            mobility="village_only", constraint="none", work_pref="self")


def test_assets_give_head_start_and_capital_note():
    with_cows = recommender.recommend({**BASE, "assets": ["livestock", "bank_account"], "investment": "none"})
    top = with_cows[0]
    assert top["course_id"] in {"dairy_farmer", "goat_farmer", "poultry_farmer"}
    assert top["breakdown"]["assets"] > 0 and "already have" in top["reasons"][0]
    no_assets = recommender.recommend({**BASE, "assets": ["none"], "investment": "none"})
    self_only = [r for r in no_assets if r["mode"] == "self"]
    assert self_only and all(r["breakdown"].get("capital") == -4.0 for r in self_only)
    assert any("PM Jan Dhan" in g for g in no_assets[0]["foundation_gaps"])


def test_local_demand_boost():
    p = {**BASE, "education": "secondary", "interests": ["computer"]}
    without = {r["course_id"]: r for r in recommender.recommend(p, top_n=50)}
    with_local = {r["course_id"]: r for r in recommender.recommend({**p, "local_market": "mobile repair is needed here"}, top_n=50)}
    assert with_local["mobile_repair"]["score"] == without["mobile_repair"]["score"] + 6
    assert with_local["mobile_repair"]["breakdown"]["local"] == 6


def test_investment_not_asked_for_wage_seekers(client):
    answers = [{"text": "Ravi"}, {"text": "22"}, {"choice": ["male"]}, {"text": "Bihar"}, {"text": "skip"},
               {"text": "12th"}, {"text": "farming"}, {"text": "student"}, {"choice": ["computer"]},
               {"text": "anywhere"}, {"text": "no"}, {"text": "salary job"}, {"choice": ["smartphone"]}]
    sid = client.post("/api/sessions", json={"lang": "en"}).json()["session_id"]
    for a in answers:
        r = client.post(f"/api/sessions/{sid}/messages", json=a).json()
    assert r["question"]["slot"] == "local_market"


def test_gemini_ack_replaces_fixed_phrase(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(llm, "last_call", lambda: {"model": "gemini-x"})
    monkeypatch.setattr(llm, "extract", lambda text, slot, lang:
                        {"family_occupation": "leather", "_ack": "Leather work is a fine skill that runs in your family."}
                        if "chappal" in text else {})
    sid = client.post("/api/sessions", json={"lang": "en"}).json()["session_id"]
    for a in ["Mohan", "35", "male", "Uttar Pradesh", "Agra", "8th"]:
        client.post(f"/api/sessions/{sid}/messages", json={"text": a})
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "my father made chappals for the village"}).json()
    assert r["messages"][0] == "Leather work is a fine skill that runs in your family."
    assert r["ai"]["ack"] is True and r["question"]["slot"] == "current_work"


def test_ack_validation_rejects_questions():
    assert "_ack" not in llm._validate({"ack": "Why do you want this?"})
    assert llm._validate({"ack": "That is a useful skill.", "local_demand": ["beauty", "bogus"]}) == \
        {"_ack": "That is a useful skill.", "local_demand": ["beauty"]}
