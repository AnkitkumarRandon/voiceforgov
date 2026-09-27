"""Generates app/data/regional.json: states (multi-script names), sector demand index and
illustrative training centres.

Demand indices (0-1) are an illustrative seed built from broad state economic profiles
(PLFS / state skill-gap reports). Replace with district skill plans for production.
"""
import json
from pathlib import Path

SECTORS = ["electrical", "green_jobs", "electronics", "apparel", "beauty", "livestock", "agriculture",
           "fisheries", "food_processing", "hospitality", "healthcare", "plumbing", "construction",
           "capital_goods", "furniture", "leather", "textiles", "handicrafts", "it_ites", "bfsi", "retail",
           "logistics", "automotive", "security"]
BASE = {s: 0.5 for s in SECTORS}
BASE.update(construction=0.6, healthcare=0.6, logistics=0.6, retail=0.55, agriculture=0.55)

STATES = {
    # key: (English, native names..., capital/major towns, sector boosts)
    "uttar_pradesh": (["Uttar Pradesh", "UP", "उत्तर प्रदेश", "यूपी"], ["Lucknow", "Kanpur", "Agra", "Varanasi", "Prayagraj"],
                      dict(leather=0.85, livestock=0.75, handicrafts=0.75, construction=0.7, apparel=0.65)),
    "bihar": (["Bihar", "बिहार"], ["Patna", "Gaya", "Muzaffarpur", "Bhagalpur"],
              dict(construction=0.75, livestock=0.7, agriculture=0.7, fisheries=0.65, food_processing=0.6)),
    "west_bengal": (["West Bengal", "Bengal", "पश्चिम बंगाल", "পশ্চিমবঙ্গ", "বাংলা"], ["Kolkata", "Howrah", "Siliguri", "Durgapur"],
                    dict(textiles=0.8, fisheries=0.85, leather=0.7, apparel=0.7, handicrafts=0.7)),
    "tamil_nadu": (["Tamil Nadu", "तमिलनाडु", "தமிழ்நாடு"], ["Chennai", "Coimbatore", "Madurai", "Tiruppur"],
                   dict(apparel=0.9, automotive=0.85, capital_goods=0.8, leather=0.8, textiles=0.8, electronics=0.75)),
    "maharashtra": (["Maharashtra", "महाराष्ट्र"], ["Mumbai", "Pune", "Nagpur", "Nashik", "Aurangabad"],
                    dict(automotive=0.85, it_ites=0.75, logistics=0.8, hospitality=0.75, bfsi=0.75, retail=0.75)),
    "rajasthan": (["Rajasthan", "राजस्थान"], ["Jaipur", "Jodhpur", "Udaipur", "Kota"],
                  dict(green_jobs=0.9, handicrafts=0.8, hospitality=0.8, livestock=0.75, textiles=0.65)),
    "madhya_pradesh": (["Madhya Pradesh", "MP", "मध्य प्रदेश"], ["Bhopal", "Indore", "Jabalpur", "Gwalior"],
                       dict(agriculture=0.8, food_processing=0.7, livestock=0.7, green_jobs=0.7, textiles=0.6)),
    "andhra_pradesh": (["Andhra Pradesh", "आंध्र प्रदेश", "ఆంధ్రప్రదేశ్"], ["Visakhapatnam", "Vijayawada", "Guntur", "Tirupati"],
                       dict(fisheries=0.9, agriculture=0.75, food_processing=0.7, electronics=0.65)),
    "telangana": (["Telangana", "तेलंगाना", "తెలంగాణ"], ["Hyderabad", "Warangal", "Karimnagar", "Nizamabad"],
                  dict(it_ites=0.85, healthcare=0.75, logistics=0.7, textiles=0.65, retail=0.7)),
    "punjab": (["Punjab", "पंजाब", "ਪੰਜਾਬ"], ["Ludhiana", "Amritsar", "Jalandhar", "Patiala"],
               dict(agriculture=0.8, livestock=0.8, apparel=0.75, capital_goods=0.7, automotive=0.7)),
    "odisha": (["Odisha", "Orissa", "ओडिशा", "ଓଡ଼ିଶା"], ["Bhubaneswar", "Cuttack", "Rourkela", "Sambalpur"],
               dict(handicrafts=0.8, textiles=0.75, fisheries=0.75, construction=0.7, capital_goods=0.65)),
    "karnataka": (["Karnataka", "कर्नाटक", "ಕರ್ನಾಟಕ"], ["Bengaluru", "Mysuru", "Hubballi", "Mangaluru"],
                  dict(it_ites=0.9, apparel=0.8, electronics=0.8, hospitality=0.7, bfsi=0.7)),
    "gujarat": (["Gujarat", "गुजरात", "ગુજરાત"], ["Ahmedabad", "Surat", "Vadodara", "Rajkot"],
                dict(textiles=0.85, capital_goods=0.8, livestock=0.8, green_jobs=0.8, logistics=0.75)),
    "haryana": (["Haryana", "हरियाणा"], ["Gurugram", "Faridabad", "Panipat", "Hisar"],
                dict(automotive=0.85, logistics=0.8, livestock=0.8, textiles=0.7, retail=0.7)),
    "jharkhand": (["Jharkhand", "झारखंड"], ["Ranchi", "Jamshedpur", "Dhanbad", "Bokaro"],
                  dict(capital_goods=0.75, construction=0.75, agriculture=0.6, handicrafts=0.6)),
    "chhattisgarh": (["Chhattisgarh", "छत्तीसगढ़"], ["Raipur", "Bilaspur", "Durg", "Korba"],
                     dict(agriculture=0.7, capital_goods=0.7, handicrafts=0.65, livestock=0.65)),
    "kerala": (["Kerala", "केरल", "കേരളം"], ["Thiruvananthapuram", "Kochi", "Kozhikode", "Thrissur"],
               dict(healthcare=0.9, hospitality=0.85, fisheries=0.8, food_processing=0.7)),
    "delhi": (["Delhi", "New Delhi", "दिल्ली"], ["New Delhi", "Delhi"],
              dict(retail=0.85, logistics=0.85, healthcare=0.8, security=0.8, hospitality=0.75, beauty=0.75)),
}

SECTOR_OF_COURSE = json.loads(Path(__file__).resolve().parent.parent.joinpath("app/data/nsqf_courses.json").read_text())["courses"]

states, demand, centres = {}, {}, []
for key, (names, towns, boosts) in STATES.items():
    states[key] = {"names": names, "towns": towns}
    d = dict(BASE)
    d.update(boosts)
    demand[key] = d
    # Illustrative centres: each major town hosts courses whose sector is in demand there.
    ranked = sorted(SECTOR_OF_COURSE, key=lambda c: -d.get(c["sector"], 0.5))
    for i, town in enumerate(towns):
        offered = [c["id"] for j, c in enumerate(ranked) if (j + i) % len(towns) == 0 or d.get(c["sector"], 0) >= 0.75]
        centres.append({
            "id": f"{key}_{i + 1}",
            "name": f"PM-AJAY Skill Centre, {town}",
            "state": key,
            "district": town,
            "courses": offered,
            "capacity": 60 + 20 * (i % 3),
            "phone": None,  # placeholder centres carry no phone number
            "illustrative": True,
        })

out = {
    "_meta": {"note": "Illustrative seed. Demand index 0-1 per sector. Centres are placeholders - load real "
                      "training-partner data from Skill India Digital / state SC corporations for production."},
    "sectors": SECTORS,
    "states": states,
    "demand": demand,
    "centres": centres,
}
Path(__file__).resolve().parent.parent.joinpath("app/data/regional.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(len(states), "states,", len(centres), "centres")
