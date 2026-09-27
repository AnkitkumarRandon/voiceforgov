from app import followups, jobs
from tests.conftest import ADMIN
from tests.test_api import run_interview

JOB = {"title": "Sewing Machine Operator", "employer": "Chennai Garments", "state": "tamil_nadu", "district": "chennai",
       "course_ids": ["sewing_machine_operator", "self_employed_tailor"], "salary_min": 11000, "salary_max": 14000,
       "openings": 20, "contact_phone": "9000000001"}


def test_admin_posts_job_and_it_appears_in_results(client):
    assert client.post("/api/admin/jobs", json=JOB).status_code == 401
    j = client.post("/api/admin/jobs", headers=ADMIN, json=JOB).json()
    assert j["district"] == "Chennai" and j["course_ids"] == JOB["course_ids"]
    sid, r = run_interview(client)       # Tamil Nadu, tailoring interest (see run_interview)
    tailoring = [x for x in r["recommendations"] if x["course_id"] in JOB["course_ids"]]
    assert tailoring and tailoring[0]["jobs"][0]["title"] == "Sewing Machine Operator"
    assert r["ncs_url"].startswith("https://www.ncs.gov.in")
    other = [x for x in r["recommendations"] if x["course_id"] not in JOB["course_ids"]]
    assert all(x["jobs"] == [] for x in other)


def test_jobs_never_cross_state_and_expire(client):
    client.post("/api/admin/jobs", headers=ADMIN, json=JOB)
    client.post("/api/admin/jobs", headers=ADMIN, json={**JOB, "title": "Old job", "expires_on": "2020-01-01"})
    assert jobs.find("sewing_machine_operator", "bihar", None) == []
    found = jobs.find("sewing_machine_operator", "tamil_nadu", "Chennai")
    assert [j["title"] for j in found] == ["Sewing Machine Operator"]


def test_validation_and_close(client):
    assert client.post("/api/admin/jobs", headers=ADMIN, json={**JOB, "course_ids": []}).status_code == 400
    assert client.post("/api/admin/jobs", headers=ADMIN, json={**JOB, "state": "atlantis"}).status_code == 400
    j = client.post("/api/admin/jobs", headers=ADMIN, json=JOB).json()
    client.post(f"/api/admin/jobs/{j['id']}/close", headers=ADMIN)
    assert client.get("/api/jobs?state=tamil_nadu").json() == []
    assert client.get("/api/admin/jobs", headers=ADMIN).json()[0]["active"] == 0


def test_followup_shows_matching_jobs_for_job_seekers(client):
    client.post("/api/admin/jobs", headers=ADMIN, json={**JOB, "course_ids": ["sewing_machine_operator", "self_employed_tailor",
                                                                              "hand_embroiderer", "handloom_weaver", "leather_goods_maker"]})
    sid, r = run_interview(client)
    client.post(f"/api/sessions/{sid}/interest", json={"index": 1, "phone": "9876543210"})
    f = next(x for x in followups.listing("all") if x["kind"] == "outcome_check")
    followups.record_reply(f["id"], "4")
    att = followups.listing("attention")
    assert att and att[0]["matching_jobs"] == 1
