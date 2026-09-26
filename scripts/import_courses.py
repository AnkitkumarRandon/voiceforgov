"""Replace the seed catalogue with an official course list (e.g. NQR export / PM-AJAY course CSV).

Expected CSV columns (extra columns ignored):
  id, qp_code, title, sector, ssc, nsqf_level, min_edu(0-6), duration_days, mode(wage|self|both),
  interests(;-separated interest keys), family_fit(;-separated), demands(;-separated),
  setting(rural|urban|both), earning_min, earning_max, skills(;-separated), women_friendly(0/1), home_based(0/1)

Usage: python scripts/import_courses.py courses.csv
"""
import csv
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "app" / "data" / "nsqf_courses.json"
split = lambda v: [x.strip() for x in (v or "").split(";") if x.strip()]


def main(path: str) -> None:
    courses = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            courses.append({
                "id": r["id"], "qp_code": r["qp_code"], "title": r["title"], "sector": r["sector"], "ssc": r.get("ssc", ""),
                "nsqf_level": int(r["nsqf_level"]), "min_edu": int(r.get("min_edu") or 0), "min_age": int(r.get("min_age") or 18),
                "duration_days": int(r.get("duration_days") or 30), "mode": r.get("mode") or "both",
                "interests": split(r.get("interests")), "family_fit": split(r.get("family_fit")),
                "demands": split(r.get("demands")), "setting": r.get("setting") or "both",
                "earning": [int(r.get("earning_min") or 0), int(r.get("earning_max") or 0)],
                "skills": split(r.get("skills")), "women_friendly": r.get("women_friendly") == "1",
                "home_based": r.get("home_based") == "1",
            })
    data = json.loads(OUT.read_text(encoding="utf-8"))
    data["courses"] = courses
    data["_meta"]["source"] = f"Imported from {Path(path).name}"
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Imported {len(courses)} courses")


if __name__ == "__main__":
    main(sys.argv[1])
