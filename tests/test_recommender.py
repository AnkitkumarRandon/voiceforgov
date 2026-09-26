from app import recommender

BASE = dict(lang="en", age=25, gender="male", state="uttar_pradesh", district="Agra", education="secondary",
            family_occupation="other", current_work="unemployed", interests=["driving"], mobility="within_state",
            constraint="none", work_pref="wage")


def ids(p):
    return [r["course_id"] for r in recommender.recommend(p)]


def test_interest_drives_top_pick():
    assert ids(BASE)[0] in {"lmv_driver", "delivery_associate", "two_wheeler_mechanic"}


def test_constraints_are_hard_filters():
    got = ids({**BASE, "constraint": "vision"})
    assert "lmv_driver" not in got
    got = ids({**BASE, "interests": ["construction"], "constraint": "standing"})
    assert not {"asst_mason", "mason_general", "bar_bender", "plumber_general"} & set(got)


def test_family_occupation_enables_rpl():
    p = {**BASE, "family_occupation": "leather", "interests": ["handicraft"], "work_pref": "either"}
    recs = recommender.recommend(p)
    leather = [r for r in recs if r["course_id"] == "leather_goods_maker"]
    assert leather and leather[0]["rpl_eligible"]
    assert any("PM Vishwakarma" == s["name"] for s in recommender.schemes_for(p, recs))


def test_village_only_prefers_local_or_home_based():
    p = {**BASE, "interests": ["tailoring"], "mobility": "village_only", "work_pref": "self", "gender": "female"}
    top = recommender.recommend(p)[0]
    assert top["course_id"] in {"self_employed_tailor", "hand_embroiderer"}


def test_low_education_gets_bridge_flag_not_exclusion():
    p = {**BASE, "education": "none", "interests": ["computer"]}
    recs = recommender.recommend(p, top_n=20)
    deo = [r for r in recs if r["course_id"] == "data_entry_operator"]
    assert not deo or deo[0]["needs_bridge"]
    assert all("digital literacy (smartphone, UPI)" in r["foundation_gaps"] for r in recs)


def test_sector_diversity_and_explanations():
    recs = recommender.recommend({**BASE, "interests": ["dairy", "agriculture"], "work_pref": "self", "mobility": "village_only"})
    sectors = [r["sector"] for r in recs]
    assert all(sectors.count(s) <= 2 for s in sectors)
    assert all(r["reasons"] and 0 <= r["score"] <= 100 for r in recs)
