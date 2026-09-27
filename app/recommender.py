"""Explainable hybrid recommender: eligibility filters + weighted scoring + skill-gap analysis.

Score (0-100) = interest fit (35) + family/traditional occupation fit (15) + regional demand (20)
              + work-preference fit (10) + mobility/location fit (10) + education/NSQF-level fit (10)
Hard filters: minimum age, physical constraints. Education below the course minimum is kept only
with a "bridge course" flag and a penalty, so low-literacy users still see a pathway.
"""
from . import catalog, govdata
from .catalog import EDU_RANK
from .i18n import REASONS, option_label, t

W_INTEREST, W_FAMILY, W_DEMAND, W_PREF, W_MOBILITY, W_LEVEL = 35, 15, 20, 10, 10, 10

# Physical demands a constraint rules out.
CONSTRAINT_EXCLUDES = {
    "standing": {"standing", "lifting", "heights"},
    "vision": {"vision", "fine_motor"},
    "hearing": {"hearing"},
    "locomotor": {"lifting", "heights", "outdoor", "locomotor"},
}

# Skills a person is likely to already hold, from traditional/current occupation (for RPL & gap analysis).
PRIOR_SKILLS = {
    "farming": {"crop planning", "plant care", "irrigation basics", "composting", "tools handling"},
    "agri_labour": {"plant care", "tools handling", "safe lifting", "harvesting"},
    "livestock": {"cattle care", "fodder management", "feeding", "goat breeds & care", "broiler/layer rearing"},
    "leather": {"leather cutting", "machine stitching", "finishing"},
    "weaving": {"loom operation", "quality"},
    "pottery": {"clay preparation", "wheel & mould work", "firing & glazing"},
    "tailoring": {"garment stitching", "measurement & cutting", "embroidery stitches"},
    "construction": {"brick laying", "mortar mixing", "site safety", "tools handling"},
    "carpentry": {"wood joinery", "measurement", "finishing & polishing"},
    "fishing": {"fish seed & feeding", "harvest & sale"},
    "sanitation": {"safety gear (PPE)"},
    "own_business": {"customer handling", "costing & pricing", "customer relations"},
    "salaried": {"teamwork"},
}

EARN_FMT = "{:,}"

# Assets that give a head start for a course (esp. for self-employment).
ASSET_FIT = {
    "land": {"organic_grower", "mushroom_grower", "micro_irrigation", "gardener", "beekeeper", "solar_pump_tech",
             "dairy_farmer", "goat_farmer", "poultry_farmer"},
    "livestock": {"dairy_farmer", "goat_farmer", "poultry_farmer"},
    "sewing_machine": {"self_employed_tailor", "sewing_machine_operator", "hand_embroiderer", "leather_goods_maker"},
    "tools": {"asst_electrician", "plumber_general", "carpenter", "welder", "two_wheeler_mechanic", "mobile_repair",
              "mason_general", "pottery_artisan", "handloom_weaver"},
    "shop_space": {"kirana_entrepreneur", "mobile_repair", "asst_beauty_therapist", "hair_stylist", "self_employed_tailor",
                   "craft_baker", "csc_vle", "two_wheeler_mechanic", "pickle_maker"},
    "smartphone": {"csc_vle", "business_correspondent", "delivery_associate"},
}
W_ASSET, W_LOCAL, W_STATE_PLACEMENT = 8, 6, 6


def local_demand(profile: dict) -> list[str]:
    """Interest categories the person says are in demand locally (Gemini-extracted, else keyword-matched)."""
    if profile.get("local_demand"):
        return profile["local_demand"]
    if profile.get("local_market"):
        from .nlu import match_choice
        return match_choice("interests", profile["local_market"], multi=True)
    return []


def _edu_rank(profile: dict) -> int:
    return EDU_RANK.get(profile.get("education") or "", 2)


def _prior_skills(profile: dict) -> set[str]:
    s = set(PRIOR_SKILLS.get(profile.get("family_occupation") or "", set()))
    s |= PRIOR_SKILLS.get(profile.get("current_work") or "", set())
    return s


def _eligible(course: dict, profile: dict) -> bool:
    age = profile.get("age")
    if age and age < course.get("min_age", 18):
        return False
    blocked = CONSTRAINT_EXCLUDES.get(profile.get("constraint") or "none", set())
    return not (blocked & set(course.get("demands", [])))


def score_course(course: dict, profile: dict) -> dict:
    lang = profile.get("lang", "en")
    interests = profile.get("interests") or []
    fam = profile.get("family_occupation")
    reasons: list[str] = []
    breakdown: dict[str, float] = {}

    # Interest
    hits = [i for i in interests if i in course["interests"]]
    if hits:
        # Primary interest of the course counts most.
        breakdown["interest"] = W_INTEREST * (1.0 if course["interests"][0] in hits else 0.75)
        reasons.append(t(REASONS, "interest", lang, x=option_label("interests", hits[0], lang)))
    else:
        breakdown["interest"] = 0.0

    # Traditional/family occupation
    rpl = False
    if fam and fam in course.get("family_fit", []):
        breakdown["family"] = W_FAMILY
        reasons.append(t(REASONS, "family", lang, x=option_label("family_occupation", fam, lang)))
        overlap = _prior_skills(profile) & set(course["skills"])
        rpl = len(overlap) >= 2
    elif profile.get("current_work") in course.get("family_fit", []):
        breakdown["family"] = W_FAMILY * 0.6
    else:
        breakdown["family"] = 0.0

    # Regional demand
    d = catalog.demand(profile.get("state")).get(course["sector"], 0.5)
    breakdown["demand"] = round(W_DEMAND * d, 2)
    if d >= 0.7:
        reasons.append(t(REASONS, "demand", lang))

    # Self vs wage employment
    pref = profile.get("work_pref") or "either"
    mode = course["mode"]
    if pref == "either" or mode == "both" or pref == mode:
        breakdown["preference"] = W_PREF if (pref == mode or pref == "either") else W_PREF * 0.8
        if pref == "self" and mode in ("self", "both"):
            reasons.append(t(REASONS, "self", lang))
        elif pref == "wage" and mode in ("wage", "both"):
            reasons.append(t(REASONS, "wage", lang))
    else:
        breakdown["preference"] = 0.0

    # Mobility vs where the work is
    mob = profile.get("mobility") or "nearby_town"
    setting = course.get("setting", "both")
    if mob == "village_only":
        m = 1.0 if (setting == "rural" or course.get("home_based")) else (0.5 if setting == "both" else 0.0)
        if m == 1.0:
            reasons.append(t(REASONS, "home" if course.get("home_based") else "local", lang))
    elif mob == "nearby_town":
        m = 1.0 if setting in ("rural", "both") else 0.6
    else:
        m = 1.0
    if profile.get("constraint") == "locomotor" and course.get("home_based"):
        m = 1.0
    breakdown["mobility"] = W_MOBILITY * m

    # Education / NSQF level fit
    edu = _edu_rank(profile)
    bridge = edu < course["min_edu"]
    if bridge:
        breakdown["level"] = -10.0 * (course["min_edu"] - edu)
    else:
        # Ideal NSQF level roughly tracks schooling; avoid under-/over-qualification.
        ideal = {0: 2, 1: 3, 2: 3, 3: 4, 4: 4, 5: 4, 6: 5}[edu]
        breakdown["level"] = W_LEVEL * max(0.0, 1 - 0.3 * abs(course["nsqf_level"] - ideal))
        if breakdown["level"] >= W_LEVEL * 0.7:
            reasons.append(t(REASONS, "level", lang))

    # Real outcomes: PMKVY placement rate in the person's state (data.gov.in, 2017-22).
    sp = govdata.state_placement(profile.get("state"))
    breakdown["state_placement"] = 0.0
    if sp and sp["national"]:
        rel = sp["rate"] / sp["national"]  # >1 = better than the national average
        if mode in ("wage", "both") and pref != "self":
            breakdown["state_placement"] = round(W_STATE_PLACEMENT * min(1.0, max(0.0, rel - 0.6) / 0.6), 1)
            if rel >= 1.0:
                reasons.append(t(REASONS, "statejobs", lang, rate=round(sp["rate"])))
        elif mode == "self" and rel < 0.85:
            # Where few trainees find jobs, self-employment deserves more weight.
            breakdown["state_placement"] = round(W_STATE_PLACEMENT * min(1.0, (0.85 - rel) / 0.25), 1)
            reasons.append(t(REASONS, "selfopt", lang, rate=round(sp["rate"])))

    # Assets the family already has (land, livestock, sewing machine, shop space...)
    assets = [a for a in profile.get("assets") or [] if course["id"] in ASSET_FIT.get(a, set())]
    breakdown["assets"] = W_ASSET if assets else 0.0
    if assets:
        reasons.insert(0, t(REASONS, "asset", lang, x=option_label("assets", assets[0], lang).lower()))

    # Work the person says is in demand around them ("local economic realities")
    local = set(local_demand(profile)) & set(course["interests"])
    breakdown["local"] = W_LOCAL if local else 0.0
    if local:
        reasons.append(t(REASONS, "localneed", lang))

    # Start-up money for self-employment
    invest = profile.get("investment")
    if mode == "self" and invest in ("none", "small") and not assets:
        breakdown["capital"] = -4.0
        reasons.append(t(REASONS, "capital", lang))

    if rpl:
        reasons.insert(0, t(REASONS, "rpl", lang))
    # Women-friendly and home-based options get a small boost for women / homemakers.
    bonus = 0.0
    if course.get("women_friendly") and (profile.get("gender") == "female" or profile.get("current_work") == "homemaker"):
        bonus += 3.0
    breakdown["bonus"] = bonus

    total = max(0.0, min(100.0, sum(breakdown.values())))
    known = _prior_skills(profile)
    gaps = [s for s in course["skills"] if s not in known]
    foundation = []
    if bridge:
        foundation.append("bridge: foundational literacy & numeracy / reach minimum education")
    has_phone = "smartphone" in (profile.get("assets") or [])
    if edu <= 2 and course["id"] != "digital_literacy" and not has_phone:
        foundation.append("digital literacy (smartphone, UPI)")
    if profile.get("assets") and "bank_account" not in profile["assets"]:
        foundation.append("open a bank account (PM Jan Dhan) to receive stipend, grants and loans")
    if mode in ("self", "both") and pref in ("self", "either"):
        foundation.append("entrepreneurship: business plan, bookkeeping, credit linkage")

    lo, hi = course["earning"]
    return {
        "course_id": course["id"],
        "qp_code": course["qp_code"],
        "title": course["title"],
        "sector": course["sector"],
        "ssc": course["ssc"],
        "nsqf_level": course["nsqf_level"],
        "duration_days": course["duration_days"],
        "mode": mode,
        "earning_range": [lo, hi],
        "earning_text": f"{EARN_FMT.format(lo)}-{EARN_FMT.format(hi)}" if hi else "-",
        "score": round(total, 1),
        "breakdown": {k: round(v, 1) for k, v in breakdown.items()},
        "reasons": reasons[:5],
        "rpl_eligible": rpl,
        "needs_bridge": bridge,
        "skill_gaps": gaps,
        "foundation_gaps": foundation,
        "centres": catalog.find_centres(course["id"], profile.get("state"), profile.get("district")),
    }


def recommend(profile: dict, top_n: int = 5) -> list[dict]:
    results = [score_course(c, profile) for c in catalog.courses() if _eligible(c, profile)]
    # Bridge course (digital literacy) is a supplement, not a headline recommendation.
    results = [r for r in results if r["course_id"] != "digital_literacy"]
    results.sort(key=lambda r: (-r["score"], r["duration_days"]))
    # Diversity: at most two courses from the same sector in the top list.
    picked, per_sector = [], {}
    for r in results:
        if per_sector.get(r["sector"], 0) >= 2:
            continue
        picked.append(r)
        per_sector[r["sector"]] = per_sector.get(r["sector"], 0) + 1
        if len(picked) == top_n:
            break
    return picked


SCHEMES = [
    {"id": "pm_ajay_gia", "name": "PM-AJAY Grant-in-Aid (GIA)",
     "benefit": "Grant support for skill development, income-generating assets and infrastructure for SC beneficiaries in PM-AJAY villages/clusters.",
     "url": "https://pmajay.dosje.gov.in"},
    {"id": "pm_daksh", "name": "PM-DAKSH",
     "benefit": "Free skilling (up-skilling, re-skilling, short-term & long-term training) with stipend for SC, OBC, EBC, DNT and safai karamcharis.",
     "url": "https://pmdaksh.dosje.gov.in"},
    {"id": "pmkvy", "name": "PMKVY 4.0 (Skill India)",
     "benefit": "Free NSQF-aligned short-term training and Recognition of Prior Learning (RPL) certification.",
     "url": "https://www.skillindiadigital.gov.in"},
    {"id": "ddu_gky", "name": "DDU-GKY",
     "benefit": "Placement-linked residential skilling for rural poor youth aged 15-35.",
     "url": "https://ddugky.gov.in"},
    {"id": "nsfdc", "name": "NSFDC loans",
     "benefit": "Concessional term loans, micro-finance and Mahila Samriddhi Yojana for SC entrepreneurs through State Channelising Agencies.",
     "url": "https://nsfdc.nic.in"},
    {"id": "pmegp", "name": "PMEGP",
     "benefit": "Margin-money subsidy (higher rate for SC & women) on bank loans for new micro-enterprises.",
     "url": "https://www.kviconline.gov.in/pmegpeportal"},
    {"id": "mudra", "name": "PM MUDRA Yojana",
     "benefit": "Collateral-free business loans (Shishu, Kishore, Tarun) for small enterprises.",
     "url": "https://www.mudra.org.in"},
    {"id": "standup_india", "name": "Stand-Up India",
     "benefit": "Bank loans from Rs 10 lakh to Rs 1 crore for SC/ST and women entrepreneurs setting up a new enterprise.",
     "url": "https://www.standupmitra.in"},
    {"id": "pm_vishwakarma", "name": "PM Vishwakarma",
     "benefit": "Skill training with stipend, toolkit incentive and collateral-free credit for traditional artisans (carpenter, potter, cobbler, tailor, mason and more).",
     "url": "https://pmvishwakarma.gov.in"},
    {"id": "namaste", "name": "NAMASTE",
     "benefit": "Safety training, PPE, health cover and capital subsidy for alternative livelihoods for sanitation workers.",
     "url": "https://socialjustice.gov.in"},
]
_SCHEME = {s["id"]: s for s in SCHEMES}


def schemes_for(profile: dict, recs: list[dict]) -> list[dict]:
    ids = ["pm_ajay_gia", "pm_daksh", "pmkvy"]
    pref = profile.get("work_pref") or "either"
    age = profile.get("age") or 25
    if pref in ("wage", "either") and 15 <= age <= 35:
        ids.append("ddu_gky")
    if pref in ("self", "either") or any(r["mode"] == "self" for r in recs[:3]):
        ids += ["nsfdc", "mudra", "pmegp"]
        if age >= 18 and (profile.get("gender") == "female" or (profile.get("education") in ("graduate", "iti_diploma"))):
            ids.append("standup_india")
    if profile.get("family_occupation") in ("carpentry", "pottery", "leather", "tailoring", "construction", "weaving"):
        ids.append("pm_vishwakarma")
    if profile.get("family_occupation") == "sanitation":
        ids.append("namaste")
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(_SCHEME[i])
    return out
