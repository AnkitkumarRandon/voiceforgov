import httpx

from app import catalog, sidh

REC = {
    "SourceId": "GR19000281", "TcName": "GOVT ITI KRISHNANAGAR-II RUNNING UNDER PTP",
    "TcSpocName": "Someone", "TcSpocEmail": "someone@example.com", "SourceSystem": "ITI", "TcSpocMobile": "9000000000",
    "TradeDetails": [{"CourseName": "Fitter (NSQF)"}, {"CourseName": "Electronics Mechanic (NSQF)"},
                     {"CourseName": "Electrician (NSQF)"}, {"CourseName": "Welder (NSQF)"},
                     {"CourseName": "Computer Operator and Programming Assistant (NSQF)"}],
    "Id": "1-18e8ee0c",
    "TcLocation": {"District": "NADIA", "AddressLine1": "Mayakole, Bahadurpur,Nadia", "AddressLine2": "",
                   "State": "WEST BENGAL", "Latitude": "23.43", "Longitude": "88.46"},
}


def rec(state, i):
    return {**REC, "Id": f"id-{state}-{i}", "SourceId": f"S{state[:3]}{i}", "TcLocation": {**REC["TcLocation"], "State": state}}


def test_normalize_maps_state_trades_and_drops_personal_fields():
    c = sidh.normalize(REC, "2026-09-27")
    assert c["state"] == "west_bengal" and c["district"] == "Nadia" and c["type"] == "ITI"
    assert c["phone"] == "9000000000" and not c["illustrative"] and c["lat"] == 23.43
    assert {"asst_electrician", "welder", "data_entry_operator", "mobile_repair"} <= set(c["courses"])
    assert "Someone" not in str(c) and "example.com" not in str(c)


def test_trade_mapping_examples():
    assert sidh.map_trade("Sewing Machine Operator") == ["sewing_machine_operator", "self_employed_tailor"]
    assert sidh.map_trade("Solar PV Installer (Suryamitra)")[0] == "solar_pv_installer"
    assert sidh.map_trade("Wheelchair assistant") == []
    assert sidh.map_trade("Dairy Farmer/Entrepreneur") == ["dairy_farmer"]


def test_unknown_state_skipped():
    assert sidh.normalize(rec("LADAKH", 1), "2026-09-27") is None


def test_fetch_state_pages_and_filters_other_states():
    pages = {1: [rec("RAJASTHAN", i) for i in range(3)] + [rec("WEST BENGAL", 9)],
             2: [rec("RAJASTHAN", i) for i in range(3, 5)]}
    bodies = []

    def handler(request):
        body = __import__("json").loads(request.content)
        bodies.append(body)
        return httpx.Response(200, json={"IsSuccess": True, "Data": pages.get(body["PageNumber"], [])})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = sidh.fetch_state("Rajasthan", page_size=4, max_pages=5, delay=0, client=client)
    assert len(out) == 5 and all(r["TcLocation"]["State"] == "RAJASTHAN" for r in out)
    assert bodies[0]["State"] == "RAJASTHAN" and [b["PageNumber"] for b in bodies] == [1, 2]


def test_fetch_stops_if_state_filter_ignored():
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"Data": [rec("WEST BENGAL", i) for i in range(4)]})))
    assert sidh.fetch_state("RAJASTHAN", page_size=4, max_pages=5, delay=0, client=client) == []


def test_real_centres_replace_samples_and_never_cross_state(monkeypatch):
    real = [sidh.normalize(rec("RAJASTHAN", 1), "2026-09-27")]
    real[0]["district"] = "Jaipur"
    monkeypatch.setattr(catalog, "centres", lambda: real + [c for c in catalog.regional()["centres"] if c["state"] != "rajasthan"])
    got = catalog.find_centres("asst_electrician", "rajasthan", "jaipur")
    assert got and got[0]["source"] == "Skill India Digital Hub"
    assert catalog.find_centres("asst_electrician", "bihar", None)[0]["state"] == "bihar"
    assert catalog.find_centres("beekeeper", "rajasthan", None) == []  # no real centre offers it -> nothing, not another state


def test_trades_seen_in_real_sidh_data():
    assert sidh.map_trade("House Keeper (NSQF)") == ["room_attendant"]
    assert sidh.map_trade("Hospital House Keeping (NSQF)") == ["room_attendant"]
    assert sidh.map_trade("Food Production (General) (NSQF)") == ["multi_cuisine_cook"]
    assert sidh.map_trade("Finance Executive (NSQF)") == ["tally_accounts"]
    assert sidh.map_trade("Health Sanitary Inspector (NSQF)") == ["housekeeping_mech_sanitation"]
    assert sidh.map_trade("Information Communication Technology SystemMaintenance (NSQF)") == ["cctv_tech"]
    assert sidh.map_trade("Architectural Draughtsman (NSQF)") == []


def test_more_real_trades():
    assert sidh.map_trade("Mechanic Two & Three Wheeler (NSQF)") == ["two_wheeler_mechanic"]
    assert sidh.map_trade("Mechanic (Tractor) (NSQF)") == ["two_wheeler_mechanic"]
    assert sidh.map_trade("Mechanic Diesel (NSQF)") == ["two_wheeler_mechanic"]
    assert sidh.map_trade("Information Technology (NSQF)") == ["data_entry_operator"]
    assert sidh.map_trade("Stenographer & Secretarial Assistant (Hindi) (NSQF)") == ["data_entry_operator"]
    assert sidh.map_trade("Marketing Executive (NSQF)") == ["retail_sales", "kirana_entrepreneur"]
    assert sidh.map_trade("Surveyor (NSQF)") == []


def test_committed_centres_file_loads():
    real = catalog.real_centres()
    if real:  # present once someone has imported SIDH data
        assert all(c["source"] == "Skill India Digital Hub" and not c["illustrative"] for c in real)
        assert sum(1 for c in real if c["courses"]) / len(real) > 0.9


def test_food_beverage_and_floriculture():
    assert sidh.map_trade("Food Beverage (NSQF)") == ["fnb_steward"]
    assert sidh.map_trade("Floriculture & Landscaping (NSQF)") == ["gardener"]
    assert sidh.map_trade("Early Childhood Educator(NSQF)") == []


def test_fetch_all_pages_uses_total_from_metadata():
    def handler(request):
        page = __import__("json").loads(request.content)["PageNumber"]
        data = [rec("UTTAR PRADESH", (page - 1) * 3 + i) for i in range(3)]
        return httpx.Response(200, json={"Data": data, "MetaData": {"TotalCount": 7}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    out = sidh.fetch_state("UTTAR PRADESH", page_size=3, max_pages=1000, delay=0, client=client)
    assert len(out) == 9  # stops after page 3 because 9 >= TotalCount 7


def test_lookup_speed_with_many_centres(monkeypatch):
    import time
    base = sidh.normalize(rec("UTTAR PRADESH", 0), "2026-09-28")
    many = [dict(base, id=f"x{i}", district=f"D{i % 75}") for i in range(20000)]
    catalog._centre_index.cache_clear()
    monkeypatch.setattr(catalog, "centres", lambda: many)
    catalog._centre_index()
    t = time.perf_counter()
    for _ in range(100):
        catalog.find_centres("asst_electrician", "uttar_pradesh", "D3")
    assert (time.perf_counter() - t) / 100 < 0.05
    catalog._centre_index.cache_clear()


def test_more_uttar_pradesh_trades():
    assert sidh.map_trade("Catering & Hospitality Assistant (NSQF)") == ["multi_cuisine_cook", "fnb_steward"]
    assert sidh.map_trade("Spa Therapy (NSQF)") == ["asst_beauty_therapist"]
    assert sidh.map_trade("Pump Operator-Cum-Mechanic (NSQF)") == ["micro_irrigation"]
    assert sidh.map_trade("Spanner work") == []


UP_DISTRICTS = ("Agra", "Ambedkar Nagar", "Lucknow", "Varanasi")


def test_match_district(monkeypatch):
    monkeypatch.setattr(catalog, "known_districts", lambda st: UP_DISTRICTS if st == "uttar_pradesh" else ())
    m = lambda t: catalog.match_district("uttar_pradesh", t)
    assert m("lucknow") == "Lucknow"
    assert m("Lucknaw") == "Lucknow"
    assert m("I live in ambedkar nagar near Akbarpur") == "Ambedkar Nagar"
    assert m("लखनऊ") is None                      # other script -> left to Gemini
    assert catalog.match_district("bihar", "Patna") is None  # no real districts known


def test_interview_snaps_district_incl_gemini(client, monkeypatch):
    from app import llm
    from app.config import settings
    monkeypatch.setattr(catalog, "known_districts", lambda st: UP_DISTRICTS if st == "uttar_pradesh" else ())
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(llm, "extract", lambda *a: {})
    monkeypatch.setattr(llm, "last_call", lambda: {"model": "gemini-x"})
    monkeypatch.setattr(llm, "pick_district", lambda said, st, ds: "Lucknow" if said == "लखनऊ" else None)
    sid = client.post("/api/sessions", json={"lang": "hi"}).json()["session_id"]
    for a in ["राम", "25", "पुरुष", "उत्तर प्रदेश"]:
        client.post(f"/api/sessions/{sid}/messages", json={"text": a})
    r = client.post(f"/api/sessions/{sid}/messages", json={"text": "लखनऊ"}).json()
    assert r["profile"]["district"] == "Lucknow"
    assert r["ai"]["fields"]["district"] == "Lucknow"
