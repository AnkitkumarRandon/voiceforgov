"""Loads the static reference data (NSQF courses, regional demand, training centres)."""
import json
import re
from functools import lru_cache

from .config import DATA_DIR

EDU_RANK = {"none": 0, "primary": 1, "middle": 2, "secondary": 3, "higher_secondary": 4, "iti_diploma": 5, "graduate": 6}

_SCRIPT_RANGES = {
    "hi": (0x0900, 0x097F), "mr": (0x0900, 0x097F), "bn": (0x0980, 0x09FF),
    "ta": (0x0B80, 0x0BFF), "te": (0x0C00, 0x0C7F),
}


@lru_cache
def courses() -> list[dict]:
    return json.loads((DATA_DIR / "nsqf_courses.json").read_text(encoding="utf-8"))["courses"]


@lru_cache
def course_index() -> dict[str, dict]:
    return {c["id"]: c for c in courses()}


@lru_cache
def regional() -> dict:
    return json.loads((DATA_DIR / "regional.json").read_text(encoding="utf-8"))


def states() -> dict[str, dict]:
    return regional()["states"]


def demand(state: str | None) -> dict[str, float]:
    return regional()["demand"].get(state or "", {})


@lru_cache
def real_centres() -> list[dict]:
    """Centres imported from Skill India Digital Hub (scripts/import_sidh_centres.py), if any."""
    f = DATA_DIR / "centres_sidh.json"
    if not f.exists():
        return []
    from .sidh import map_trade  # local import: sidh imports catalog

    out = json.loads(f.read_text(encoding="utf-8"))["centres"]
    for c in out:
        # Re-link trades on load so improvements to the trade mapping apply without re-importing.
        linked = []
        for tr in c.get("trades", []):
            linked += [x for x in map_trade(tr) if x not in linked]
        c["courses"] = linked
    return out


@lru_cache
def centres() -> list[dict]:
    """Real SIDH centres where imported; sample centres only for states with no real data."""
    real = real_centres()
    covered = {c["state"] for c in real}
    return real + [c for c in regional()["centres"] if c["state"] not in covered]


def _in_script(s: str, lang: str) -> bool:
    lo, hi = _SCRIPT_RANGES[lang]
    return any(lo <= ord(ch) <= hi for ch in s)


def state_label(key: str, lang: str) -> str:
    names = states().get(key, {}).get("names", [key])
    if lang in _SCRIPT_RANGES:
        for n in names:
            if _in_script(n, lang):
                return n
        # Marathi/Hindi share Devanagari; others fall back to Hindi name if present, then English.
    return names[0]


def state_options(lang: str) -> list[dict]:
    return [{"key": k, "label": state_label(k, lang)} for k in states()]


@lru_cache
def _centre_index() -> dict[tuple[str, str], list[dict]]:
    """(state, course_id) -> centres, built once so lookups stay fast with thousands of centres."""
    idx: dict[tuple[str, str], list[dict]] = {}
    for c in centres():
        for cid in c["courses"]:
            idx.setdefault((c["state"], cid), []).append(c)
    return idx


@lru_cache
def known_districts(state: str) -> tuple[str, ...]:
    """District names (as used by imported real centres) for a state."""
    return tuple(sorted({c["district"] for c in real_centres() if c["state"] == state and c["district"]}))


def match_district(state: str | None, text: str) -> str | None:
    """Map what the person said ('lucknow', 'Lucknaw', 'I live in Lucknow city') to a known district."""
    import difflib

    ds = known_districts(state) if state else ()
    t = re.sub(r"\s+", " ", text or "").strip()
    if not ds or not t:
        return None
    lower = {d.lower(): d for d in ds}
    if t.lower() in lower:
        return lower[t.lower()]
    for d in sorted(ds, key=len, reverse=True):  # longest first: "Ambedkar Nagar" before "Nagar"
        if re.search(r"(?<![a-z])" + re.escape(d.lower()) + r"(?![a-z])", t.lower()):
            return d
    close = difflib.get_close_matches(t.title(), ds, n=1, cutoff=0.8)
    return close[0] if close else None


def find_centres(course_id: str, state: str | None, district: str | None, limit: int = 3) -> list[dict]:
    if state:
        # Never suggest a centre in another state.
        pool = _centre_index().get((state, course_id), [])
    else:
        pool = [c for c in centres() if course_id in c["courses"]]
    d = re.sub(r"\s+", " ", district or "").strip().lower()
    # Same district first, then real centres before sample ones.
    return sorted(pool, key=lambda c: (0 if d and c["district"].lower() == d else 1,
                                       1 if c.get("illustrative") else 0))[:limit]
