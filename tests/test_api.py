import xml.etree.ElementTree as ET

from app import llm
from app.config import settings
from tests.conftest import ADMIN


def run_interview(client, lang="en", answers=None):
    r = client.post("/api/sessions", json={"lang": lang}).json()
    sid = r["session_id"]
    answers = answers or [
        {"text": "my name is Ramesh"}, {"text": "I am 23 years old"}, {"choice": ["male"]},
        {"text": "Tamil Nadu"}, {"text": "skip"}, {"text": "10th pass"}, {"text": "weaving"},
        {"text": "daily wage labour"}, {"choice": ["tailoring", "handicraft"]}, {"text": "nearby town"},
        {"text": "no"}, {"text": "either"}, {"text": "sewing machine and a smartphone"}, {"text": "5 hazar"},
        {"text": "tailoring is in demand here"},
    ]
    for a in answers:
        r = client.post(f"/api/sessions/{sid}/messages", json=a).json()
    return sid, r


def test_meta(client):
    m = client.get("/api/meta").json()
    assert len(m["languages"]) == 6 and m["courses"] >= 40


def test_full_web_interview(client):
    sid, r = run_interview(client)
    assert r["done"] and r["status"] == "completed"
    p = r["profile"]
    assert p["name"] == "Ramesh" and p["age"] == 23 and p["state"] == "tamil_nadu" and "district" not in p
    assert p["education"] == "secondary" and p["family_occupation"] == "weaving"
    assert len(r["recommendations"]) == 5 and r["schemes"]
    ok = client.post(f"/api/sessions/{sid}/interest", json={"index": 1}).json()
    assert ok["ok"]


def test_retry_on_unclear_answer(client):
    r = client.post("/api/sessions", json={"lang": "hi"}).json()
    sid = r["session_id"]
    client.post(f"/api/sessions/{sid}/messages", json={"text": "राम"})
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "पता नहीं क्या बोलूँ"}).json()
    assert r["understood"] is False and r["question"]["slot"] == "age"


def test_volunteered_facts_skip_questions(client):
    r = client.post("/api/sessions", json={"lang": "en"}).json()
    sid = r["session_id"]
    client.post(f"/api/sessions/{sid}/messages", json={"text": "Priya"})
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "I am 30 years, studied till 12th"}).json()
    assert r["profile"]["education"] == "higher_secondary"
    assert r["question"]["slot"] == "gender"


def test_stateless_recommend(client):
    r = client.post("/api/recommend", json={"interests": ["solar"], "state": "rajasthan", "education": "secondary", "age": 22}).json()
    assert r["recommendations"][0]["sector"] == "green_jobs"


def test_whatsapp_flow(client):
    def wa(body):
        res = client.post("/whatsapp/webhook", data={"From": "whatsapp:+919900000001", "Body": body})
        assert res.status_code == 200
        return ET.fromstring(res.text).find("Message").text

    assert "1. English" in wa("hi")
    assert "?" in wa("2")  # Hindi selected -> greeting + first question
    for ans in ["सीता", "28", "2", "बिहार", "Patna", "3", "4", "5", "1", "2", "1", "3", "3", "2", "0"]:
        last = wa(ans)
    assert "1." in last and "(1-5)" in last
    assert "पीएम-अजय" in wa("1")


def test_ivr_twiml(client):
    res = client.post("/ivr/voice", data={"CallSid": "CA1", "From": "+911234"})
    root = ET.fromstring(res.text)
    assert root.find("Gather") is not None
    res = client.post("/ivr/gather", data={"CallSid": "CA1", "Digits": "2"})
    g = ET.fromstring(res.text).find("Gather")
    assert g.get("language") == "hi-IN"
    # name is optional -> 0 skips it
    res = client.post("/ivr/gather", data={"CallSid": "CA1", "Digits": "0"})
    assert "उम्र" in res.text
    # silence repeats the question
    res = client.post("/ivr/gather", data={"CallSid": "CA1"})
    assert "उम्र" in res.text


def test_generic_gateway(client):
    r = client.post("/api/channels/sms/message", json={"sender": "+91999", "text": "hello"}).json()
    assert "English" in r["reply"]


def test_admin_requires_token(client):
    assert client.get("/api/admin/stats").status_code == 401
    assert client.get("/api/admin/stats", headers={"X-Admin-Token": "nope"}).status_code == 401


def test_admin_workflow(client):
    run_interview(client)
    assert client.post("/api/admin/seed-demo?n=20", headers=ADMIN).json()["created"] == 20
    s = client.get("/api/admin/stats", headers=ADMIN).json()
    assert s["beneficiaries"] == 21 and sum(s["funnel"].values()) > 0
    items = client.get("/api/admin/beneficiaries?q=Ramesh", headers=ADMIN).json()["items"]
    bid = next(b["id"] for b in items if b["channel"] == "web")  # demo seed may also contain a "Ramesh"
    d = client.get(f"/api/admin/beneficiaries/{bid}", headers=ADMIN).json()
    assert d["transcript"] and d["recommendations"]
    e = client.post("/api/admin/enrollments", headers=ADMIN,
                    json={"beneficiary_id": bid, "course_id": d["recommendations"][0]["course_id"], "status": "enrolled"}).json()
    e = client.patch(f"/api/admin/enrollments/{e['id']}", headers=ADMIN,
                     json={"status": "placed", "employer": "Tiruppur Garments", "monthly_income": 12000}).json()
    assert e["status"] == "placed"
    assert client.patch(f"/api/admin/enrollments/{e['id']}", headers=ADMIN, json={"status": "bogus"}).status_code == 400
    plan = client.get("/api/admin/perspective-plan", headers=ADMIN).json()
    assert plan and plan[0]["courses"][0]["suggested_batches"] >= 1
    p = client.post("/api/admin/partners", headers=ADMIN, json={"kind": "employer", "name": "ACME", "state": "bihar"}).json()
    assert client.get("/api/admin/partners?kind=employer", headers=ADMIN).json()[0]["id"] == p["id"]
    csv_text = client.get("/api/admin/export/beneficiaries.csv", headers=ADMIN).text
    assert csv_text.startswith("id,name") and "Ramesh" in csv_text


def test_llm_extraction_merges(client, monkeypatch):
    """With Gemini enabled, facts the rules miss are taken from the model's structured output."""
    monkeypatch.setattr(settings, "llm_enabled", True)
    calls = []

    def fake_extract(text, slot, lang):
        calls.append(slot)
        return {"family_occupation": "pottery", "interests": ["handicraft"]} if "mitti" in text else {}

    monkeypatch.setattr(llm, "extract", fake_extract)
    monkeypatch.setattr(llm, "counsellor_summary", lambda *a: "Summary")
    r = client.post("/api/sessions", json={"lang": "en"}).json()
    sid = r["session_id"]
    for a in ["Gita", "30", "female", "Odisha", "Cuttack", "8th"]:
        r = client.post(f"/api/sessions/{sid}/messages", json={"text": a}).json()
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "hamare ghar mein sab mitti ka saaman banate hain"}).json()
    assert r["profile"]["family_occupation"] == "pottery"
    assert r["profile"]["interests"] == ["handicraft"]
    assert r["question"]["slot"] == "current_work"


def test_llm_disabled_is_noop():
    assert llm.extract("anything", "age", "hi") == {}


def test_ai_contribution_reported(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(llm, "extract", lambda text, slot, lang: {"family_occupation": "pottery"} if "mitti" in text else {})
    monkeypatch.setattr(llm, "last_call", lambda: {"model": "gemini-x", "key": "AIza…abcd"})
    sid = client.post("/api/sessions", json={"lang": "en"}).json()["session_id"]
    for a in ["Gita", "30", "female", "Odisha", "Cuttack", "8th"]:
        r = client.post(f"/api/sessions/{sid}/messages", json={"text": a}).json()
    assert r["ai"]["called"] and r["ai"]["fields"] == {}          # rules understood "8th"
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "ghar mein mitti ka kaam"}).json()
    assert r["ai"] == {"called": True, "fields": {"family_occupation": "pottery"}, "model": "gemini-x"}


def test_twilio_signature_enforced(client, monkeypatch):
    from app.routers.channels import twilio_signature
    monkeypatch.setattr(settings, "twilio_token", "tok123")
    monkeypatch.setattr(settings, "twilio_validate", True)
    monkeypatch.setattr(settings, "public_base_url", "https://saathi.example.org")
    form = {"CallSid": "CA9", "From": "+911234"}
    assert client.post("/ivr/voice", data=form).status_code == 403
    sig = twilio_signature("https://saathi.example.org/ivr/voice", form, "tok123")
    ok = client.post("/ivr/voice", data=form, headers={"X-Twilio-Signature": sig})
    assert ok.status_code == 200 and "<Gather" in ok.text
    assert client.post("/whatsapp/webhook", data={"From": "x", "Body": "hi"}, headers={"X-Twilio-Signature": "bad"}).status_code == 403


def test_call_me_requires_config(client):
    assert client.post("/api/admin/ivr/call-me", json={"to": "9876543210"}).status_code == 401
    r = client.post("/api/admin/ivr/call-me", headers=ADMIN, json={"to": "9876543210"})
    assert r.status_code == 400 and "TWILIO_ACCOUNT_SID" in r.json()["detail"]


def test_production_refuses_default_admin_token(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(settings, "production", True)
    monkeypatch.setattr(settings, "admin_token", "change-me")
    import pytest
    with pytest.raises(RuntimeError):
        with TestClient(app):
            pass
