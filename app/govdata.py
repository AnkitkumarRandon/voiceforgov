"""Official statistics from data.gov.in used to ground recommendations in real outcomes.

PMKVY state placement (2017-18 to 2021-22): yearly "Placement %" can exceed 100% (people placed
in one year were certified in an earlier one) and has NA gaps, so we use a pooled 5-year rate:
sum(reported placed) / sum(certified) over years where both are reported.
"""
import json
from functools import lru_cache

from .config import DATA_DIR

PLACEMENT_FILE = DATA_DIR / "govdata" / "pmkvy_state_placement_2017_22.json"
MIN_CERTIFIED = 5000  # ignore states with too few trainees for a meaningful rate


def _num(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


@lru_cache
def placement() -> dict:
    if not PLACEMENT_FILE.exists():
        return {"states": {}, "national": None, "meta": {}}
    from .sidh import state_key  # local import: sidh -> catalog

    raw = json.loads(PLACEMENT_FILE.read_text(encoding="utf-8"))
    years = sorted({f["label"].split(" - ")[0] for f in raw["fields"][1:]})
    out, nat_c, nat_p = {}, 0, 0
    for row in raw["data"]:
        cert = placed = 0
        used = []
        for i, y in enumerate(years):
            c, p = _num(row[1 + 3 * i]), _num(row[2 + 3 * i])
            if c and p is not None:
                cert += c
                placed += p
                used.append(y)
        nat_c += cert
        nat_p += placed
        key = state_key(row[0])
        if key and cert >= MIN_CERTIFIED:
            out[key] = {"name": row[0], "certified": cert, "placed": placed,
                        "rate": round(100 * placed / cert, 1), "years": f"{used[0]} to {used[-1]}" if used else ""}
    national = round(100 * nat_p / nat_c, 1) if nat_c else None
    return {"states": out, "national": national, "meta": raw.get("_meta", {}), "years": f"{years[0]} to {years[-1]}"}


def state_placement(state: str | None) -> dict | None:
    p = placement()
    s = p["states"].get(state or "")
    if not s:
        return None
    return {**s, "national": p["national"], "source": "data.gov.in", "dataset": p["meta"].get("title"),
            "url": p["meta"].get("url")}
