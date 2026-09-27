"""Skill India Digital Hub (SIDH) training-centre import.

SIDH's public training-centre finder (skillindiadigital.gov.in/training-centres) loads its list
from POST https://api-fe.skillindiadigital.gov.in/api/trainingcenters/filter with a JSON body
like {"PageNumber": 1, "PageSize": 18, "State": "RAJASTHAN", ...}. Each record carries the centre
name, type (ITI / PMKVY / ...), location (state, district, address, lat/long), a contact mobile
and the trades it offers. This module turns those records into the app's centre format and maps
trade names onto our NSQF course ids.
"""
import json
import logging
import re
import time
from datetime import date
from pathlib import Path

import httpx

from . import catalog

log = logging.getLogger("aajeevika.sidh")

API_URL = "https://api-fe.skillindiadigital.gov.in/api/trainingcenters/filter"
HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.skillindiadigital.gov.in",
    "Referer": "https://www.skillindiadigital.gov.in/training-centres",
    "User-Agent": "Mozilla/5.0 (AajeevikaSaathi importer; contact via project README)",
}
SOURCE = "Skill India Digital Hub"

# Trade/course name patterns (as published on SIDH) -> our NSQF course ids.
TRADE_MAP: list[tuple[str, list[str]]] = [
    (r"solar|suryamitra", ["solar_pv_installer", "solar_pump_tech"]),
    (r"electric vehicle|\bev\b", ["ev_service"]),
    (r"electrician|wireman|electrical", ["asst_electrician"]),
    (r"mobile|smartphone|handset", ["mobile_repair"]),
    (r"cctv|system ?maintenance|network", ["cctv_tech"]),
    (r"electronics? mechanic|electronic", ["mobile_repair", "cctv_tech"]),
    (r"embroider", ["hand_embroiderer"]),
    (r"sewing|tailor|dress ?making|garment|apparel|fashion", ["sewing_machine_operator", "self_employed_tailor"]),
    (r"beauty|cosmetolog|make ?up|skin|\bspa\b", ["asst_beauty_therapist"]),
    (r"\bhair", ["hair_stylist"]),
    (r"dairy|milk", ["dairy_farmer"]),
    (r"goat", ["goat_farmer"]),
    (r"poultry", ["poultry_farmer"]),
    (r"organic", ["organic_grower"]),
    (r"mushroom", ["mushroom_grower"]),
    (r"irrigation|pump operator", ["micro_irrigation"]),
    (r"garden|horticult|nursery|floricultur|landscap", ["gardener"]),
    (r"\bbee", ["beekeeper"]),
    (r"fish|aqua", ["aquaculture_worker"]),
    (r"pickle|food process|fruit|vegetable|preserv", ["pickle_maker"]),
    (r"bak(er|ery)", ["craft_baker"]),
    (r"\bcook|chef|kitchen|culinary|food production|catering", ["multi_cuisine_cook"]),
    (r"food (and |& )?beverage|steward|waiter|hospitality assistant", ["fnb_steward"]),
    (r"house ?keep|room attendant", ["room_attendant"]),
    (r"general duty|\bgda\b", ["general_duty_assistant"]),
    (r"home health|care ?giver|patient care|geriatric", ["home_health_aide"]),
    (r"plumb", ["plumber_general"]),
    (r"mason", ["asst_mason", "mason_general"]),
    (r"bar bend|steel fix", ["bar_bender"]),
    (r"weld|fitter|sheet metal|machinist|turner", ["welder"]),
    (r"carpent|wood|furniture", ["carpenter"]),
    (r"footwear|shoe", ["footwear_cutter"]),
    (r"leather", ["leather_goods_maker"]),
    (r"weav|loom|handloom", ["handloom_weaver"]),
    (r"potter|terracotta|ceramic", ["pottery_artisan"]),
    (r"tally|account|finance executive", ["tally_accounts"]),
    (r"business correspondent|banking|\bbfsi\b", ["business_correspondent"]),
    (r"common service|\bcsc\b|village level", ["csc_vle"]),
    (r"computer|data entry|\bcopa\b|\bit\b|information technology|software|office|stenograph|secretarial", ["data_entry_operator"]),
    (r"digital literacy", ["digital_literacy"]),
    (r"retail|sales|store|marketing", ["retail_sales", "kirana_entrepreneur"]),
    (r"deliver|courier", ["delivery_associate"]),
    (r"warehouse|packer|packing", ["warehouse_packer"]),
    (r"driver|driving", ["lmv_driver"]),
    (r"wheeler|motor ?cycle|mechanic.*(motor|vehicle|auto|diesel|tractor|agricultur)|automobile|automotive", ["two_wheeler_mechanic"]),
    (r"security", ["security_guard"]),
    (r"sanitation|sanitary|sewer|septic", ["housekeeping_mech_sanitation"]),
]


def map_trade(name: str) -> list[str]:
    n = (name or "").lower()
    out: list[str] = []
    for pattern, ids in TRADE_MAP:
        if re.search(pattern, n):
            out += [i for i in ids if i not in out]
    return out


def state_key(name: str | None) -> str | None:
    """'UTTAR PRADESH' / 'Uttar Pradesh' -> 'uttar_pradesh' (only states the app knows)."""
    if not name:
        return None
    n = re.sub(r"\s+", " ", name).strip().lower()
    for key, info in catalog.states().items():
        if n in (x.lower() for x in info["names"]) or n == key.replace("_", " "):
            return key
    return None


def records_of(payload: dict) -> list[dict]:
    """The centre list inside an API response ({IsSuccess, StatusCode, Message, Data, MetaData})."""
    data = payload.get("Data", payload) if isinstance(payload, dict) else payload
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list) and v and isinstance(v[0], dict) and "TcName" in v[0]:
                return v
    return []


def total_count(payload: dict) -> int | None:
    """Total number of matching centres, if the API reports it in MetaData."""
    meta = payload.get("MetaData") if isinstance(payload, dict) else None
    if isinstance(meta, dict):
        for k, v in meta.items():
            if re.search(r"total.*(count|record)|^count$|totalitems", k, re.IGNORECASE) and isinstance(v, int):
                return v
    return None


def normalize(rec: dict, fetched_on: str) -> dict | None:
    loc = rec.get("TcLocation") or {}
    st = state_key(loc.get("State"))
    if not st or not rec.get("TcName"):
        return None
    trades = [t.get("CourseName", "") for t in rec.get("TradeDetails") or [] if t.get("CourseName")]
    courses = []
    for tr in trades:
        courses += [c for c in map_trade(tr) if c not in courses]
    address = ", ".join(x for x in (loc.get("AddressLine1"), loc.get("AddressLine2")) if x)
    try:
        lat, lon = float(loc.get("Latitude")), float(loc.get("Longitude"))
    except (TypeError, ValueError):
        lat = lon = None
    return {
        "id": f"sidh_{rec.get('SourceId') or rec.get('Id')}",
        "name": rec["TcName"].strip().title(),
        "state": st,
        "district": (loc.get("District") or "").strip().title(),
        "address": address,
        "lat": lat, "lon": lon,
        "type": rec.get("SourceSystem"),
        # Only the centre's published contact number is kept; the SPOC's personal name/email are not stored.
        "phone": (rec.get("TcSpocMobile") or "").strip() or None,
        "trades": trades,
        "courses": courses,
        "capacity": None,
        "illustrative": False,
        "source": SOURCE,
        "fetched_on": fetched_on,
    }


def fetch_state(state_name: str, page_size: int = 50, max_pages: int = 20, delay: float = 2.0,
                client: httpx.Client | None = None) -> list[dict]:
    """Page through the SIDH filter API for one state. Returns raw records for that state only."""
    client = client or httpx.Client(timeout=30, headers=HEADERS)
    want = state_name.strip().upper()
    out, seen = [], set()
    for page in range(1, max_pages + 1):
        body = {"selectedDistrict": "", "selectedState": "", "selectedCenterType": "", "selectedSourceSystem": "",
                "CandidateId": "", "PageNumber": page, "PageSize": page_size, "State": want}
        r = client.post(API_URL, json=body)
        r.raise_for_status()
        recs = records_of(r.json())
        new = [x for x in recs if x.get("Id") not in seen]
        seen.update(x.get("Id") for x in recs)
        mine = [x for x in new if ((x.get("TcLocation") or {}).get("State") or "").strip().upper() == want]
        out += mine
        total = total_count(r.json())
        log.info("%s page %d: %d records, %d in state%s", want, page, len(recs), len(mine),
                 f" ({len(out)}/{total} so far)" if total else f" ({len(out)} so far)")
        if len(recs) < page_size or not new or (total and len(out) >= total):
            break
        if page == max_pages:
            log.warning("Stopped at --max-pages %d; more centres may exist for %s (raise --max-pages)", max_pages, want)
        if recs and not mine:
            log.warning("API returned records from other states - the State filter may have been ignored")
            break
        time.sleep(delay)
    return out


def load_raw_dir(path: Path) -> list[dict]:
    """Records from files saved by scripts/fetch_sidh_centres.py."""
    out = []
    for f in sorted(path.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        if "trainingcenters/filter" not in d.get("source_url", ""):
            continue
        payload = d["data"].get("body", d["data"]) if isinstance(d.get("data"), dict) else d.get("data")
        out += records_of(payload)
    return out


def build(records: list[dict], fetched_on: str | None = None) -> list[dict]:
    fetched_on = fetched_on or date.today().isoformat()
    by_id = {}
    for rec in records:
        c = normalize(rec, fetched_on)
        if c:
            by_id[c["id"]] = c
    return sorted(by_id.values(), key=lambda c: (c["state"], c["district"], c["name"]))
