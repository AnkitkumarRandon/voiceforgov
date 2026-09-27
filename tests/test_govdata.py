from app import govdata, recommender
from tests.conftest import ADMIN

BASE = dict(lang="en", age=25, gender="male", district=None, education="secondary", family_occupation="other",
            current_work="unemployed", interests=["tailoring"], mobility="within_state", constraint="none")


def test_pooled_rates_ignore_na_and_over_100_years():
    up = govdata.state_placement("uttar_pradesh")
    assert up["certified"] == 607397 and up["placed"] == 309968 and up["rate"] == 51.0
    assert 50 < up["national"] < 55 and up["source"] == "data.gov.in"
    # Chandigarh / Ladakh etc. are not app states; unknown state -> None
    assert govdata.state_placement("atlantis") is None


def test_high_placement_state_boosts_wage_courses_with_reason():
    recs = {r["course_id"]: r for r in recommender.recommend({**BASE, "state": "andhra_pradesh", "work_pref": "wage"}, top_n=50)}
    smo = recs["sewing_machine_operator"]
    assert smo["breakdown"]["state_placement"] == 6.0
    assert any("PMKVY-trained people got placed" in x for x in smo["reasons"])


def test_low_placement_state_favours_self_employment():
    recs = {r["course_id"]: r for r in recommender.recommend({**BASE, "state": "maharashtra", "work_pref": "either"}, top_n=50)}
    tailor = recs["self_employed_tailor"]
    assert tailor["breakdown"]["state_placement"] > 0
    assert any("own work is a strong option" in x for x in tailor["reasons"])
    assert recs["sewing_machine_operator"]["breakdown"]["state_placement"] < 6


def test_stats_endpoints(client):
    assert client.get("/api/stats/placement?state=bihar").json()["rate"] == 51.3
    assert "states" in client.get("/api/stats/placement").json()
    s = client.get("/api/admin/stats?state=tamil_nadu", headers=ADMIN).json()
    assert s["benchmark"]["rate"] == 62.9
