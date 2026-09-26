"""Synthetic demo data so dashboards are meaningful during a demo. Clearly marked channel='demo'."""
import random

from . import catalog, db, recommender
from .i18n import OPTIONS

NAMES = ["Ramesh", "Sunita", "Pooja", "Arjun", "Kavita", "Mahesh", "Lakshmi", "Suresh", "Anita", "Vijay",
         "Rekha", "Raju", "Meena", "Gopal", "Savitri", "Manoj", "Radha", "Kiran", "Deepak", "Geeta"]


def seed(n: int = 60, rng_seed: int | None = None) -> int:
    rng = random.Random(rng_seed)
    states = list(catalog.states().items())
    for _ in range(n):
        st, info = rng.choice(states)
        profile = {
            "name": rng.choice(NAMES), "phone": f"9{rng.randint(100000000, 999999999)}",
            "age": rng.randint(18, 45), "gender": rng.choice(["male", "female", "female", "male", "other"]),
            "state": st, "district": rng.choice(info["towns"]),
            "education": rng.choice(list(OPTIONS["education"])),
            "family_occupation": rng.choice(list(OPTIONS["family_occupation"])),
            "current_work": rng.choice(list(OPTIONS["current_work"])),
            "interests": rng.sample(list(OPTIONS["interests"]), rng.randint(1, 3)),
            "mobility": rng.choice(list(OPTIONS["mobility"])),
            "constraint": rng.choice(["none"] * 6 + ["standing", "vision", "hearing", "locomotor"]),
            "work_pref": rng.choice(list(OPTIONS["work_pref"])),
            "lang": rng.choice(["hi", "hi", "mr", "bn", "ta", "te", "en"]), "channel": "demo",
        }
        bid = db.upsert_beneficiary(profile)
        recs = recommender.recommend(profile)
        db.save_recommendations(bid, recs)
        if recs and rng.random() < 0.7:
            status = rng.choice(["interested", "enrolled", "in_training", "completed", "dropped", "placed", "placed", "self_employed"])
            e = db.add_enrollment(bid, recs[0]["course_id"], recs[0]["centres"][0]["id"] if recs[0]["centres"] else None)
            fields = {"status": status}
            if status in ("placed", "self_employed"):
                lo, hi = recs[0]["earning_range"]
                fields["monthly_income"] = rng.randint(lo or 6000, hi or 12000)
                fields["employer"] = "Self" if status == "self_employed" else rng.choice(["Local MSME", "Retail chain", "Hospital", "Garment unit"])
            db.update_enrollment(e["id"], fields)
    return n
