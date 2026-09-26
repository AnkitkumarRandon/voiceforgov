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


def centres() -> list[dict]:
    return regional()["centres"]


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


def find_centres(course_id: str, state: str | None, district: str | None, limit: int = 3) -> list[dict]:
    pool = [c for c in centres() if course_id in c["courses"]]
    if state:
        in_state = [c for c in pool if c["state"] == state]
        pool = in_state or pool
    if district:
        d = district.strip().lower()
        pool.sort(key=lambda c: 0 if re.sub(r"\s+", " ", c["district"].lower()) == d else 1)
    return pool[:limit]
