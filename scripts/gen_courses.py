"""Generates app/data/nsqf_courses.json (seed catalogue).

QP codes/levels are a curated seed for demo purposes; verify against the National
Qualifications Register (nqr.gov.in) and the PM-AJAY course list before production,
or replace the file via scripts/import_courses.py.
"""
import json
from pathlib import Path

C = []


def add(id, qp, title, sector, ssc, lvl, edu, days, mode, interests, family, demands, setting,
        earn, skills, women=False, home=False, age=18):
    C.append(dict(id=id, qp_code=qp, title=title, sector=sector, ssc=ssc, nsqf_level=lvl,
                  min_edu=edu, min_age=age, duration_days=days, mode=mode, interests=interests,
                  family_fit=family, demands=demands, setting=setting, earning=earn,
                  skills=skills, women_friendly=women, home_based=home))


# id, qp, title, sector, ssc, level, min_edu, days, mode, interests, family_fit, demands, setting, earning, skills
add("asst_electrician", "CON/Q0602", "Assistant Electrician", "electrical", "Construction SSC", 3, 2, 60, "both",
    ["electrical", "construction"], ["construction"], ["standing", "heights", "vision"], "both", [9000, 15000],
    ["house wiring", "electrical safety", "meter & switchboard fitting", "fault finding"])
add("solar_pv_installer", "SGJ/Q0101", "Solar PV Installer (Suryamitra)", "green_jobs", "Skill Council for Green Jobs", 4, 3, 90, "both",
    ["solar", "electrical"], ["construction", "farming"], ["standing", "heights", "outdoor", "vision"], "rural", [10000, 18000],
    ["solar panel installation", "basic electrical", "inverter & battery", "site safety"])
add("solar_pump_tech", "SGJ/Q0107", "Solar Pump Technician", "green_jobs", "Skill Council for Green Jobs", 4, 3, 45, "both",
    ["solar", "agriculture", "electrical"], ["farming", "agri_labour"], ["outdoor", "vision"], "rural", [9000, 16000],
    ["solar pump installation", "basic electrical", "irrigation basics", "customer service"])
add("mobile_repair", "ELE/Q8104", "Mobile Phone Hardware Repair Technician", "electronics", "Electronics SSC", 4, 3, 60, "both",
    ["mobile_repair"], [], ["vision", "fine_motor"], "both", [8000, 20000],
    ["smartphone disassembly", "soldering", "fault diagnosis", "customer handling"], women=True)
add("cctv_tech", "ELE/Q4605", "CCTV Installation Technician", "electronics", "Electronics SSC", 4, 3, 45, "both",
    ["mobile_repair", "electrical"], [], ["heights", "vision"], "urban", [10000, 18000],
    ["camera installation", "DVR/NVR setup", "cabling", "basic networking"])
add("sewing_machine_operator", "AMH/Q0301", "Sewing Machine Operator", "apparel", "Apparel, Made-Ups & Home Furnishing SSC", 4, 1, 60, "wage",
    ["tailoring"], ["tailoring", "weaving"], ["fine_motor", "vision"], "both", [8000, 13000],
    ["industrial sewing machine", "garment stitching", "quality checks", "workplace safety"], women=True)
add("self_employed_tailor", "AMH/Q1947", "Self Employed Tailor", "apparel", "Apparel, Made-Ups & Home Furnishing SSC", 4, 1, 90, "self",
    ["tailoring"], ["tailoring", "weaving"], ["fine_motor", "vision"], "rural", [6000, 15000],
    ["measurement & cutting", "garment stitching", "costing & pricing", "customer handling"], women=True, home=True)
add("hand_embroiderer", "AMH/Q1001", "Hand Embroiderer", "apparel", "Apparel, Made-Ups & Home Furnishing SSC", 3, 0, 45, "self",
    ["tailoring", "handicraft"], ["tailoring", "weaving"], ["fine_motor", "vision"], "rural", [5000, 10000],
    ["embroidery stitches", "design transfer", "finishing", "selling to buyers"], women=True, home=True)
add("asst_beauty_therapist", "BWS/Q0101", "Assistant Beauty Therapist", "beauty", "Beauty & Wellness SSC", 3, 2, 60, "both",
    ["beauty"], [], ["standing", "vision"], "both", [7000, 14000],
    ["facial & cleanup", "threading & waxing", "hygiene", "client handling"], women=True, home=True)
add("hair_stylist", "BWS/Q0201", "Assistant Hair Stylist", "beauty", "Beauty & Wellness SSC", 3, 2, 60, "both",
    ["beauty"], [], ["standing", "vision"], "both", [8000, 16000],
    ["hair cutting", "styling", "hygiene", "client handling"], women=True)
add("dairy_farmer", "AGR/Q4101", "Dairy Farmer / Entrepreneur", "livestock", "Agriculture SSC", 4, 0, 30, "self",
    ["dairy", "agriculture"], ["livestock", "farming", "agri_labour"], ["standing", "lifting", "outdoor"], "rural", [8000, 20000],
    ["cattle care", "fodder management", "clean milk production", "dairy business planning"], women=True, home=True)
add("goat_farmer", "AGR/Q4201", "Goat Farmer", "livestock", "Agriculture SSC", 3, 0, 30, "self",
    ["dairy", "agriculture"], ["livestock", "agri_labour", "farming"], ["outdoor"], "rural", [6000, 15000],
    ["goat breeds & care", "feeding", "disease prevention", "marketing livestock"], women=True, home=True)
add("poultry_farmer", "AGR/Q4306", "Small Poultry Farmer", "livestock", "Agriculture SSC", 3, 0, 30, "self",
    ["dairy", "agriculture"], ["livestock", "agri_labour", "farming"], ["standing"], "rural", [6000, 15000],
    ["broiler/layer rearing", "biosecurity", "feed management", "marketing eggs & birds"], women=True, home=True)
add("organic_grower", "AGR/Q1201", "Organic Grower", "agriculture", "Agriculture SSC", 4, 1, 30, "self",
    ["agriculture"], ["farming", "agri_labour"], ["outdoor", "standing"], "rural", [7000, 18000],
    ["organic inputs", "composting", "crop planning", "certification & marketing"])
add("mushroom_grower", "AGR/Q7803", "Mushroom Grower", "agriculture", "Agriculture SSC", 3, 0, 30, "self",
    ["agriculture", "cooking"], ["farming", "agri_labour"], [], "rural", [6000, 15000],
    ["spawn & substrate", "climate control", "harvesting", "packing & selling"], women=True, home=True)
add("micro_irrigation", "AGR/Q1002", "Micro Irrigation Technician", "agriculture", "Agriculture SSC", 4, 3, 30, "both",
    ["agriculture", "construction"], ["farming", "agri_labour"], ["outdoor", "standing"], "rural", [8000, 15000],
    ["drip & sprinkler layout", "pipe fitting", "maintenance", "farmer advisory"])
add("gardener", "AGR/Q0801", "Gardener", "agriculture", "Agriculture SSC", 4, 1, 30, "both",
    ["agriculture"], ["farming", "agri_labour"], ["outdoor", "standing"], "both", [8000, 14000],
    ["nursery raising", "plant care", "landscaping", "tools handling"])
add("beekeeper", "AGR/Q2301", "Bee Keeper", "agriculture", "Agriculture SSC", 3, 0, 30, "self",
    ["agriculture"], ["farming", "agri_labour"], ["outdoor"], "rural", [5000, 12000],
    ["bee colony care", "honey extraction", "hive management", "honey marketing"])
add("aquaculture_worker", "AGR/Q4901", "Aquaculture Worker", "fisheries", "Agriculture SSC", 3, 0, 30, "both",
    ["agriculture", "dairy"], ["fishing"], ["outdoor", "standing"], "rural", [7000, 14000],
    ["pond preparation", "fish seed & feeding", "water quality", "harvest & sale"])
add("pickle_maker", "FIC/Q0101", "Pickle Making Technician", "food_processing", "Food Industry Capacity & Skill Initiative", 3, 0, 30, "self",
    ["cooking"], ["farming"], [], "rural", [5000, 12000],
    ["food hygiene (FSSAI)", "pickle recipes & preservation", "packaging & labelling", "selling"], women=True, home=True)
add("craft_baker", "FIC/Q5005", "Craft Baker", "food_processing", "Food Industry Capacity & Skill Initiative", 4, 2, 45, "both",
    ["cooking"], [], ["standing"], "both", [8000, 16000],
    ["bread & biscuit making", "oven operation", "food hygiene", "costing"], women=True, home=True)
add("multi_cuisine_cook", "THC/Q3006", "Multi Cuisine Cook", "hospitality", "Tourism & Hospitality SSC", 4, 2, 90, "wage",
    ["cooking", "hospitality"], [], ["standing"], "urban", [10000, 18000],
    ["Indian & continental cooking", "kitchen hygiene", "food costing", "teamwork"], women=True)
add("fnb_steward", "THC/Q0301", "Food & Beverage Service Steward", "hospitality", "Tourism & Hospitality SSC", 4, 3, 60, "wage",
    ["hospitality", "sales"], [], ["standing", "hearing"], "urban", [9000, 15000],
    ["table service", "guest communication", "hygiene", "basic English"])
add("room_attendant", "THC/Q0202", "Room Attendant", "hospitality", "Tourism & Hospitality SSC", 4, 2, 45, "wage",
    ["hospitality"], ["sanitation"], ["standing", "lifting"], "urban", [9000, 14000],
    ["room cleaning standards", "linen handling", "guest etiquette", "safety & hygiene"], women=True)
add("general_duty_assistant", "HSS/Q5101", "General Duty Assistant", "healthcare", "Healthcare SSC", 4, 3, 90, "wage",
    ["healthcare"], [], ["standing", "lifting", "hearing"], "both", [10000, 16000],
    ["patient care", "infection control", "vital signs", "first aid"], women=True)
add("home_health_aide", "HSS/Q5102", "Home Health Aide", "healthcare", "Healthcare SSC", 4, 3, 60, "wage",
    ["healthcare"], [], ["standing"], "both", [10000, 18000],
    ["elderly care", "hygiene support", "first aid", "communication"], women=True)
add("plumber_general", "PSC/Q0104", "Plumber (General)", "plumbing", "Indian Plumbing SSC", 4, 2, 60, "both",
    ["construction"], ["construction", "sanitation"], ["standing", "lifting"], "both", [10000, 20000],
    ["pipe fitting", "sanitary installation", "leak repair", "tools handling"])
add("asst_mason", "CON/Q0101", "Assistant Mason", "construction", "Construction SSC", 2, 0, 30, "wage",
    ["construction"], ["construction", "agri_labour"], ["standing", "lifting", "outdoor", "heights"], "both", [9000, 14000],
    ["brick laying", "mortar mixing", "plastering basics", "site safety"])
add("mason_general", "CON/Q0103", "Mason General", "construction", "Construction SSC", 4, 1, 60, "both",
    ["construction"], ["construction"], ["standing", "lifting", "outdoor", "heights"], "both", [12000, 22000],
    ["masonry work", "plastering", "reading drawings", "estimation"])
add("bar_bender", "CON/Q0105", "Bar Bender & Steel Fixer", "construction", "Construction SSC", 3, 0, 45, "wage",
    ["construction", "welding"], ["construction"], ["standing", "lifting", "outdoor", "heights"], "urban", [11000, 18000],
    ["bar bending schedule", "steel fixing", "tools handling", "site safety"])
add("welder", "CSC/Q0204", "Welding Technician", "capital_goods", "Capital Goods SSC", 4, 3, 90, "both",
    ["welding"], ["construction"], ["standing", "vision"], "urban", [12000, 22000],
    ["arc welding", "gas cutting", "reading drawings", "welding safety"])
add("carpenter", "FFS/Q0102", "Carpenter - Wooden Furniture", "furniture", "Furniture & Fittings SSC", 4, 1, 60, "both",
    ["handicraft", "construction"], ["carpentry"], ["standing", "fine_motor"], "both", [10000, 20000],
    ["wood joinery", "power tools", "finishing & polishing", "measurement"])
add("leather_goods_maker", "LSS/Q2301", "Leather Goods Stitcher", "leather", "Leather SSC", 3, 0, 45, "both",
    ["handicraft"], ["leather"], ["fine_motor", "vision"], "both", [8000, 14000],
    ["leather cutting", "machine stitching", "finishing", "quality checks"], women=True, home=True)
add("footwear_cutter", "LSS/Q2101", "Cutter - Footwear", "leather", "Leather SSC", 4, 1, 60, "wage",
    ["handicraft"], ["leather"], ["standing", "fine_motor"], "urban", [9000, 15000],
    ["pattern reading", "leather cutting", "material saving", "machine safety"])
add("handloom_weaver", "TSC/Q7301", "Handloom Weaver", "textiles", "Textile SSC", 3, 0, 45, "self",
    ["handicraft", "tailoring"], ["weaving"], ["fine_motor", "vision"], "rural", [6000, 12000],
    ["loom operation", "design & dyeing basics", "quality", "market linkage"], women=True, home=True)
add("pottery_artisan", "HCS/Q9001", "Terracotta & Pottery Artisan", "handicrafts", "Handicrafts & Carpet SSC", 3, 0, 45, "self",
    ["handicraft"], ["pottery"], ["fine_motor"], "rural", [6000, 12000],
    ["clay preparation", "wheel & mould work", "firing & glazing", "online & fair selling"], home=True)
add("data_entry_operator", "SSC/Q2212", "Domestic Data Entry Operator", "it_ites", "IT-ITeS SSC", 4, 4, 60, "wage",
    ["computer"], [], ["vision"], "urban", [9000, 15000],
    ["typing (Hindi/English)", "MS Office", "data accuracy", "email & internet"], women=True)
add("csc_vle", "SSC/Q2210", "Common Service Centre Operator (VLE)", "it_ites", "IT-ITeS SSC", 4, 3, 45, "self",
    ["computer", "sales"], [], ["vision"], "rural", [7000, 18000],
    ["e-governance services", "digital payments", "computer basics", "customer service"], women=True)
add("tally_accounts", "BSC/Q8101", "Accounts Assistant using Tally", "bfsi", "BFSI SSC", 4, 4, 60, "wage",
    ["computer"], [], ["vision"], "urban", [10000, 17000],
    ["bookkeeping", "Tally & GST", "MS Excel", "banking basics"], women=True)
add("business_correspondent", "BSC/Q0201", "Business Correspondent & Facilitator", "bfsi", "BFSI SSC", 4, 3, 30, "self",
    ["sales", "computer"], [], [], "rural", [7000, 15000],
    ["banking products", "micro-ATM & AEPS", "KYC", "financial literacy"], women=True)
add("retail_sales", "RAS/Q0104", "Retail Sales Associate", "retail", "Retailers Association SSC", 4, 3, 45, "wage",
    ["sales"], [], ["standing", "hearing"], "urban", [9000, 15000],
    ["customer handling", "billing", "stock display", "product knowledge"], women=True)
add("kirana_entrepreneur", "RAS/Q0701", "Retail Trainee Associate / Small Store Owner", "retail", "Retailers Association SSC", 3, 1, 30, "self",
    ["sales"], [], [], "rural", [6000, 15000],
    ["inventory", "digital payments", "credit & pricing", "customer relations"], women=True, home=True)
add("delivery_associate", "LSC/Q2305", "Delivery Associate", "logistics", "Logistics SSC", 3, 2, 30, "wage",
    ["logistics", "driving"], [], ["outdoor", "lifting"], "urban", [10000, 18000],
    ["route planning", "app-based delivery", "cash handling", "customer etiquette"])
add("warehouse_packer", "LSC/Q2306", "Warehouse Packer", "logistics", "Logistics SSC", 3, 1, 30, "wage",
    ["logistics"], ["agri_labour", "construction"], ["standing", "lifting"], "urban", [9000, 14000],
    ["packing standards", "labelling & scanning", "safe lifting", "inventory basics"], women=True)
add("lmv_driver", "ASC/Q9703", "Commercial Vehicle Driver (LMV)", "automotive", "Automotive SSC", 4, 2, 45, "both",
    ["driving"], [], ["vision", "hearing", "locomotor"], "both", [12000, 22000],
    ["safe driving", "traffic rules", "vehicle upkeep", "licence preparation"])
add("two_wheeler_mechanic", "ASC/Q1411", "Two & Three Wheeler Service Technician", "automotive", "Automotive SSC", 4, 2, 60, "both",
    ["driving", "welding"], [], ["standing", "fine_motor"], "both", [9000, 18000],
    ["engine servicing", "brake & clutch repair", "EV basics", "customer handling"])
add("ev_service", "ASC/Q1463", "EV Service Technician", "automotive", "Automotive SSC", 4, 3, 60, "both",
    ["driving", "electrical", "solar"], [], ["standing", "vision"], "urban", [12000, 22000],
    ["battery & motor basics", "EV diagnostics", "charging systems", "electrical safety"])
add("security_guard", "MEP/Q7199", "Unarmed Security Guard", "security", "Management & Entrepreneurship SSC", 4, 3, 30, "wage",
    ["sales"], ["sanitation"], ["standing", "vision", "hearing"], "urban", [10000, 16000],
    ["access control", "emergency response", "reporting", "fire safety"])
add("housekeeping_mech_sanitation", "PSC/Q0301", "Sanitation & Mechanised Cleaning Technician", "plumbing", "Indian Plumbing SSC", 3, 0, 30, "both",
    ["construction", "hospitality"], ["sanitation"], ["standing"], "both", [10000, 16000],
    ["mechanised sewer cleaning", "safety gear (PPE)", "machine operation", "sanitation entrepreneurship"])
add("digital_literacy", "SSC/Q9701", "Digital Literacy & Smartphone Use (Bridge)", "it_ites", "IT-ITeS SSC", 1, 0, 15, "both",
    ["computer", "sales", "mobile_repair"], [], [], "both", [0, 0],
    ["smartphone basics", "UPI payments", "government apps (UMANG, DigiLocker)", "online safety"], women=True, home=True, age=15)

out = {
    "_meta": {
        "source": "Curated seed catalogue for AAJEEVIKA SAATHI demo",
        "note": "Verify QP codes / NSQF levels against nqr.gov.in and the PM-AJAY course list before production. "
                "Replace using scripts/import_courses.py with the official CSV.",
        "education_scale": {"0": "none", "1": "primary (5th)", "2": "middle (8th)", "3": "10th", "4": "12th",
                            "5": "ITI/diploma", "6": "graduate"},
    },
    "courses": C,
}
Path(__file__).resolve().parent.parent.joinpath("app/data/nsqf_courses.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=1))
print(len(C), "courses written")
