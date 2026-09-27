"""Rule-based multilingual understanding (works offline, no API keys).

Matches free speech/text in English, Hinglish, Hindi, Marathi, Bengali, Tamil and Telugu
against slot options using option labels plus a dialect/synonym lexicon. When an
ANTHROPIC_API_KEY is configured, app.llm adds a model-based extractor on top of this.
"""
import re
import unicodedata

from . import catalog
from .i18n import OPTIONS, SLOTS

# Native digit sets -> ASCII
_DIGITS = {}
for base in (0x0966, 0x09E6, 0x0BE6, 0x0C66):  # Devanagari, Bengali, Tamil, Telugu
    for i in range(10):
        _DIGITS[chr(base + i)] = str(i)

NUMBER_WORDS = {
    # en
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "first": 1, "second": 2, "third": 3,
    # hi / mr (romanised + native)
    "ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5, "chhah": 6, "saat": 7, "aath": 8, "nau": 9,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5, "छह": 6, "सात": 7, "आठ": 8, "नौ": 9,
    "दोन": 2, "पाच": 5, "सहा": 6, "नऊ": 9,
    # bn
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6, "সাত": 7, "আট": 8, "নয়": 9,
    # ta
    "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9,
    # te
    "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9,
}

TENS_EN = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60}
AGE_WORDS = {
    "बीस": 20, "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25, "छब्बीस": 26, "सत्ताईस": 27,
    "अट्ठाईस": 28, "उनतीस": 29, "तीस": 30, "पैंतीस": 35, "चालीस": 40, "पैंतालीस": 45, "पचास": 50,
    "अठारह": 18, "उन्नीस": 19, "सत्रह": 17, "सोलह": 16,
    "bees": 20, "pachis": 25, "pachchis": 25, "tees": 30, "chalis": 40, "pachas": 50, "athara": 18, "unnis": 19,
}

SKIP_WORDS = ["skip", "pass", "next", "don't know", "dont know", "no idea", "छोड़", "छोड़ो", "पता नहीं", "मालूम नहीं",
              "वगळा", "माहित नाही", "বাদ", "জানি না", "தவிர்", "தெரியாது", "దాటవేయి", "తెలియదు", "pata nahi", "chodo"]

RESTART_WORDS = ["restart", "start again", "reset", "फिर से शुरू", "शुरू से", "hi", "hello", "namaste", "नमस्ते"]

# Synonyms / dialect words per option (in addition to the option labels themselves).
LEXICON: dict[str, dict[str, list[str]]] = {
    "gender": {
        "male": ["male", "man", "boy", "purush", "aadmi", "ladka", "mard", "पुरुष", "आदमी", "लड़का", "मर्द", "मुलगा", "পুরুষ", "ছেলে", "ஆண்", "పురుషుడు", "అబ్బాయి"],
        "female": ["female", "woman", "girl", "lady", "mahila", "aurat", "ladki", "stri", "महिला", "औरत", "लड़की", "स्त्री", "बाई", "मुलगी", "মহিলা", "মেয়ে", "பெண்", "స్త్రీ", "అమ్మాయి", "మహిళ"],
        "other": ["other", "transgender", "trans", "kinnar", "किन्नर", "ट्रांसजेंडर", "तृतीय पंथी"],
    },
    "education": {
        "none": ["no school", "never studied", "illiterate", "not studied", "anpadh", "nahi padha", "अनपढ़", "नहीं पढ़", "निरक्षर", "शाळा नाही", "শিক্ষা নেই", "নিরক্ষর", "படிக்கவில்லை", "చదువుకోలేదు"],
        "primary": ["5th", "fifth", "primary", "class 5", "paanchvi", "पांचवी", "पाँचवीं", "पाँचवी", "प्राइमरी", "पाचवी", "পঞ্চম", "ஐந்தாம்", "ఐదవ"],
        "middle": ["8th", "eighth", "class 8", "middle", "aathvi", "आठवीं", "आठवी", "मिडिल", "অষ্টম", "எட்டாம்", "ఎనిమిదవ"],
        "secondary": ["10th", "tenth", "matric", "high school", "sslc", "class 10", "dasvi", "दसवीं", "दसवी", "मैट्रिक", "हाई स्कूल", "दहावी", "মাধ্যমিক", "দশম", "பத்தாம்", "எஸ்எஸ்எல்சி", "పదవ", "పది"],
        "higher_secondary": ["12th", "twelfth", "inter", "intermediate", "puc", "hsc", "class 12", "barvi", "बारहवीं", "बारहवी", "इंटर", "बारावी", "উচ্চমাধ্যমিক", "দ্বাদশ", "பன்னிரண்டாம்", "ప్లస్ టూ", "ఇంటర్"],
        "iti_diploma": ["iti", "diploma", "polytechnic", "आईटीआई", "डिप्लोमा", "पॉलिटेक्निक", "आयटीआय", "আইটিআই", "ডিপ্লোমা", "ஐடிஐ", "டிப்ளமோ", "ఐటీఐ", "డిప్లొమా"],
        "graduate": ["graduate", "graduation", "degree", "ba", "b.a", "bsc", "b.sc", "bcom", "b.com", "ma", "m.a", "post graduate", "ग्रेजुएट", "स्नातक", "बीए", "डिग्री", "पदवी", "স্নাতক", "গ্র্যাজুয়েট", "பட்டம்", "பட்டதாரி", "డిగ్రీ"],
    },
    "family_occupation": {
        "farming": ["farmer", "farming", "kheti", "kisan", "kisani", "agriculture", "खेती", "किसान", "किसानी", "शेती", "शेतकरी", "চাষ", "কৃষক", "விவசாயம்", "விவசாயி", "వ్యవసాయం", "రైతు"],
        "agri_labour": ["farm labour", "khet mazdoor", "khetihar", "agricultural labour", "खेत मज़दूर", "खेतिहर", "खेत में मजदूरी", "शेतमजूर", "খেতমজুর", "விவசாயக் கூலி", "వ్యవసాయ కూలీ"],
        "leather": ["leather", "cobbler", "mochi", "shoe", "chamda", "chamde", "चमड़ा", "चमड़े", "मोची", "जूते", "चर्म", "চামড়া", "মুচি", "தோல்", "செருப்பு", "తోలు", "చెప్పులు"],
        "weaving": ["weaver", "weaving", "handloom", "bunkar", "bunai", "loom", "बुनकर", "बुनाई", "हथकरघा", "करघा", "विणकर", "হাতে বোনা", "তাঁতি", "তাঁত", "நெசவு", "நெசவாளர்", "నేత", "చేనేత"],
        "pottery": ["potter", "pottery", "kumhar", "clay", "matka", "कुम्हार", "मिट्टी", "मटका", "कुंभार", "কুমোর", "মাটির", "குயவர்", "மண்பாண்ட", "కుమ్మరి", "కుండ"],
        "tailoring": ["tailor", "darzi", "silai", "stitching", "दर्जी", "सिलाई", "शिंपी", "দর্জি", "সেলাই", "தையல்", "టైలర్", "దర్జీ", "కుట్టు"],
        "construction": ["mason", "construction", "rajmistri", "mistri", "building", "labour", "राजमिस्त्री", "मिस्त्री", "निर्माण", "गवंडी", "बांधकाम", "রাজমিস্ত্রি", "নির্মাণ", "கொத்தனார்", "கட்டுமான", "తాపీ", "నిర్మాణ"],
        "carpentry": ["carpenter", "carpentry", "badhai", "wood", "furniture", "बढ़ई", "लकड़ी", "सुतार", "ছুতোর", "কাঠ", "தச்சர்", "தச்சு", "వడ్రంగి"],
        "fishing": ["fish", "fisher", "fishing", "machhli", "machhuara", "मछली", "मछुआरा", "मासे", "कोळी", "মাছ", "জেলে", "மீன்", "மீனவர்", "చేప", "జాలరి"],
        "livestock": ["cattle", "cow", "buffalo", "goat", "poultry", "hen", "pashupalan", "bakri", "gaay", "bhains", "पशु", "गाय", "भैंस", "बकरी", "मुर्गी", "पशुपालन", "गुरे", "शेळी", "গরু", "ছাগল", "মুরগি", "পশুপালন", "மாடு", "ஆடு", "கோழி", "கால்நடை", "ఆవు", "మేక", "కోళ్ళు", "పశు"],
        "sanitation": ["sanitation", "safai", "sweeper", "cleaning", "sewer", "manual scavenging", "सफ़ाई", "सफाई", "झाड़ू", "सीवर", "स्वच्छता", "সাফাই", "ঝাড়ুদার", "துப்புரவு", "పారిశుద్ధ్య", "స్వీపర్"],
        "other": ["other", "something else", "अन्य", "कुछ और", "इतर", "অন্য", "மற்ற", "ఇతర"],
    },
    "current_work": {
        "unemployed": ["unemployed", "no work", "no job", "looking for work", "berozgar", "khali", "kuch nahi", "बेरोज़गार", "बेरोजगार", "कोई काम नहीं", "खाली", "काम नहीं", "बेकार", "কাজ নেই", "বেকার", "வேலை இல்லை", "పని లేదు", "నిరుద్యోగ"],
        "daily_wage": ["daily wage", "labour", "labourer", "mazdoor", "majdoori", "dihadi", "मज़दूरी", "मजदूरी", "दिहाड़ी", "मजदूर", "रोजंदारी", "মজুর", "দিনমজুর", "கூலி", "కూలీ", "కూలి"],
        "farming": ["farming", "kheti", "खेती", "शेती", "চাষ", "விவசாயம்", "వ్యవసాయం"],
        "own_business": ["business", "shop", "dukaan", "vyapar", "self employed", "दुकान", "व्यापार", "धंधा", "व्यवसाय", "ব্যবসা", "দোকান", "கடை", "தொழில்", "వ్యాపారం", "దుకాణం"],
        "salaried": ["job", "salary", "naukri", "service", "नौकरी", "नोकरी", "तनख्वाह", "চাকরি", "சம்பளம்", "ఉద్యోగం", "జీతం"],
        "student": ["student", "studying", "college", "school", "padhai", "पढ़ाई", "छात्र", "विद्यार्थी", "কলেজ", "ছাত্র", "மாணவர்", "విద్యార్థి"],
        "homemaker": ["homemaker", "housewife", "home", "ghar", "grihini", "गृहिणी", "घर का काम", "घर संभालती", "গৃহিণী", "இல்லத்தரசி", "గృహిణి"],
    },
    "interests": {
        "electrical": ["electric", "electrician", "wiring", "bijli", "बिजली", "इलेक्ट्रीशियन", "वायरिंग", "वीज", "বিদ্যুৎ", "ইলেকট্রিশিয়ান", "மின்", "ఎలక్ట్రీషియన్", "కరెంటు"],
        "mobile_repair": ["mobile", "phone", "electronics", "repair", "tv", "मोबाइल", "फ़ोन", "फोन", "रिपेयर", "मरम्मत", "मोबाईल", "মোবাইল", "মেরামত", "கைபேசி", "மொபைல்", "మొబైల్", "రిపేర్"],
        "tailoring": ["tailor", "sewing", "stitching", "silai", "garment", "सिलाई", "कपड़े", "दर्जी", "शिवण", "সেলাই", "தையல்", "కుట్టు", "టైలర్"],
        "beauty": ["beauty", "parlour", "parlor", "makeup", "salon", "hair", "mehndi", "ब्यूटी", "पार्लर", "मेकअप", "मेहंदी", "सैलून", "বিউটি", "পার্লার", "அழகு", "பார்லர்", "బ్యూటీ", "పార్లర్"],
        "driving": ["driver", "driving", "gaadi", "vehicle", "auto", "truck", "taxi", "mechanic", "ड्राइवर", "गाड़ी", "ड्राइविंग", "मैकेनिक", "ড্রাইভার", "গাড়ি", "ஓட்டுநர்", "டிரைவர்", "డ్రైవర్", "బండి"],
        "computer": ["computer", "office", "typing", "data entry", "laptop", "कंप्यूटर", "कम्प्यूटर", "ऑफिस", "टाइपिंग", "संगणक", "কম্পিউটার", "கணினி", "கம்ப்யூட்டர்", "కంప్యూటర్"],
        "cooking": ["cook", "cooking", "food", "khana", "chef", "bakery", "pickle", "achar", "खाना", "रसोई", "कुक", "अचार", "बेकरी", "स्वयंपाक", "রান্না", "খাবার", "சமையல்", "వంట"],
        "agriculture": ["farming", "agriculture", "kheti", "organic", "mushroom", "खेती", "जैविक", "मशरूम", "शेती", "চাষ", "விவசாயம்", "వ్యవసాయం"],
        "dairy": ["dairy", "cow", "goat", "poultry", "milk", "doodh", "bakri", "murgi", "डेयरी", "दूध", "गाय", "बकरी", "मुर्गी", "पशुपालन", "दुग्ध", "দুধ", "গরু", "ছাগল", "মুরগি", "பால்", "மாடு", "கோழி", "పాడి", "పాలు", "కోళ్ళు"],
        "construction": ["construction", "mason", "plumber", "plumbing", "building", "निर्माण", "प्लंबर", "राजमिस्त्री", "बांधकाम", "নির্মাণ", "প্লাম্বার", "கட்டுமான", "பிளம்பர்", "నిర్మాణ", "ప్లంబర్"],
        "healthcare": ["health", "hospital", "nurse", "nursing", "caregiver", "patient", "अस्पताल", "नर्स", "स्वास्थ्य", "देखभाल", "दवाखाना", "হাসপাতাল", "নার্স", "மருத்துவ", "செவிலியர்", "ఆసుపత్రి", "నర్సు"],
        "sales": ["sales", "shop", "selling", "customer", "store", "दुकान", "बिक्री", "सेल्स", "विक्री", "দোকান", "বিক্রি", "விற்பனை", "అమ్మకాలు", "షాప్"],
        "handicraft": ["handicraft", "craft", "weaving", "leather", "pottery", "embroidery", "हस्तशिल्प", "कढ़ाई", "बुनाई", "चमड़ा", "हस्तकला", "হস্তশিল্প", "কারুকাজ", "கைவினை", "హస్తకళ"],
        "solar": ["solar", "green energy", "सोलर", "सौर", "সৌর", "சூரிய", "சோலார்", "సోలార్", "సౌర"],
        "welding": ["welding", "welder", "machine", "fitter", "वेल्डिंग", "वेल्डर", "मशीन", "फिटर", "ওয়েল্ডিং", "வெல்டிங்", "వెల్డింగ్"],
        "hospitality": ["hotel", "restaurant", "housekeeping", "waiter", "होटल", "रेस्टोरेंट", "हॉटेल", "হোটেল", "ஹோட்டல்", "హోటల్"],
        "logistics": ["delivery", "warehouse", "courier", "packing", "godown", "डिलीवरी", "गोदाम", "कूरियर", "पैकिंग", "ডেলিভারি", "গুদাম", "டெலிவரி", "கிடங்கு", "డెలివరీ", "గిడ్డంగి"],
    },
    "mobility": {
        "village_only": ["village", "gaon", "ghar ke paas", "not go out", "can't travel", "गाँव", "गांव", "घर के पास", "बाहर नहीं", "गावात", "গ্রাম", "கிராம", "గ్రామ", "ఊరు"],
        "nearby_town": ["nearby", "town", "city", "district", "kasba", "shahar", "पास", "कस्बा", "शहर", "ज़िला", "जवळ", "শহর", "কাছে", "நகர", "அருகில்", "పట్టణ", "దగ్గర"],
        "within_state": ["state", "rajya", "राज्य", "राज्यात", "রাজ্য", "மாநில", "రాష్ట్ర"],
        "anywhere": ["anywhere", "any city", "outside", "bahar", "kahin bhi", "कहीं भी", "बाहर", "कुठेही", "যেকোনো", "எங்கும்", "ఎక్కడైనా"],
    },
    "constraint": {
        "none": ["no", "none", "nothing", "fine", "healthy", "koi nahi", "nahi", "कोई नहीं", "कोई दिक्कत नहीं", "नहीं", "ठीक", "नाही", "না", "নেই", "இல்லை", "లేదు"],
        "standing": ["standing", "stand", "lift", "back pain", "weight", "khade", "खड़े", "कमर", "वज़न", "वजन", "उभे", "দাঁড়া", "நிற்க", "నిలబడ"],
        "vision": ["see", "vision", "eye", "blind", "aankh", "आँख", "आंख", "दिखाई", "नज़र", "अंधा", "दिसत", "চোখ", "দেখতে", "கண்", "பார்வை", "కంటి", "చూపు"],
        "hearing": ["hear", "hearing", "deaf", "kaan", "कान", "सुनाई", "बहरा", "ऐकू", "কানে", "শুনতে", "காது", "கேட்க", "చెవి", "వినికిడి"],
        "locomotor": ["walk", "leg", "wheelchair", "disabled", "handicap", "pair", "पैर", "चलने", "विकलांग", "दिव्यांग", "पाय", "চলা", "পা", "கால்", "நடக்க", "కాలు", "నడవ"],
    },
    "work_pref": {
        "self": ["own business", "self employ", "business", "apna kaam", "dhandha", "khud ka", "अपना काम", "अपना धंधा", "खुद का", "व्यापार", "स्वतःचा", "ব্যবসা", "নিজের", "சொந்த", "தொழில்", "సొంత", "వ్యాపారం"],
        "wage": ["job", "salary", "naukri", "service", "company", "नौकरी", "तनख्वाह", "तनख़्वाह", "वेतन", "नोकरी", "চাকরি", "বেতন", "சம்பள", "வேலை", "ఉద్యోగం", "జీతం"],
        "either": ["either", "both", "any", "anything", "dono", "koi bhi", "दोनों", "कोई भी", "कोणतेही", "দুটোই", "যেকোনো", "எதுவானாலும்", "ఏదైనా", "రెండూ"],
    },
}

LEXICON["assets"] = {
    "land": ["land", "farm", "field", "zameen", "zamin", "khet", "ज़मीन", "जमीन", "खेत", "शेत", "जमीन आहे", "জমি", "நிலம்", "வயல்", "భూమి", "పొలం"],
    "livestock": ["cow", "buffalo", "goat", "hen", "poultry", "cattle", "gaay", "bhains", "bakri", "murgi", "गाय", "भैंस", "बकरी", "मुर्गी", "मुर्गियाँ", "पशु", "गुरे", "शेळी", "कोंबडी", "গরু", "ছাগল", "মুরগি", "மாடு", "ஆடு", "கோழி", "ఆవు", "గేదె", "మేక", "కోడి"],
    "sewing_machine": ["sewing machine", "silai machine", "सिलाई मशीन", "शिलाई मशीन", "সেলাই মেশিন", "தையல் இயந்திரம்", "కుట్టు మిషన్"],
    "tools": ["tools", "tool kit", "equipment", "auzar", "औज़ार", "औजार", "अवजारे", "যন্ত্রপাতি", "கருவி", "పనిముట్లు"],
    "shop_space": ["shop", "dukaan", "dukan", "space", "jagah", "दुकान", "जगह", "जागा", "দোকান", "கடை", "దుకాణం", "షాప్"],
    "smartphone": ["smartphone", "smart phone", "android", "स्मार्टफोन", "स्मार्टफ़ोन", "স্মার্টফোন", "ஸ்மார்ட்போன்", "స్మార్ట్‌ఫోన్"],
    "bank_account": ["bank", "account", "khata", "jan dhan", "बैंक", "खाता", "जन धन", "बँक", "ব্যাংক", "வங்கி", "బ్యాంక్"],
    "none": ["nothing", "none", "kuch nahi", "कुछ नहीं", "कुछ भी नहीं", "काहीही नाही", "কিছুই নেই", "எதுவும் இல்லை", "ఏమీ లేదు"],
}
LEXICON["investment"] = {
    "none": ["nothing", "no money", "none", "kuch nahi", "paisa nahi", "पैसे नहीं", "कुछ नहीं", "पैसा नहीं", "पैसे नाहीत", "টাকা নেই", "பணம் இல்லை", "డబ్బు లేదు"],
    "small": ["little", "thoda", "थोड़ा", "थोड़े", "थोडे", "অল্প", "கொஞ்சம்", "కొంచెం"],
    "large": ["lakh", "lac", "लाख", "লাখ", "லட்சம்", "లక్ష"],
}

_THOUSAND = r"(hazar|hazaar|thousand|k\b|हज़ार|हजार|हजार|হাজার|ஆயிரம்|వేలు|వేల)"


def parse_amount(text: str) -> int | None:
    """Rupee amount in free speech: '5000', '5 hazar', '२० हज़ार', '1 lakh'."""
    n = normalize(text).replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*" + _THOUSAND, n)
    if m:
        return int(float(m.group(1)) * 1000)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(lakh|lac|लाख|লাখ|லட்சம்|లక్ష)", n)
    if m:
        return int(float(m.group(1)) * 100000)
    m = re.search(r"\b(\d{3,})\b", n)
    return int(m.group(1)) if m else None


def investment_band(amount: int) -> str:
    return "none" if amount <= 0 else "small" if amount <= 10000 else "medium" if amount <= 50000 else "large"


NAME_PREFIXES = [
    r"my name is", r"i am", r"i'm", r"this is", r"call me", r"name is", r"mera naam", r"naam",
    r"मेरा नाम", r"नाम", r"माझं नाव", r"माझे नाव", r"আমার নাম", r"என் பெயர்", r"నా పేరు",
]
NAME_SUFFIXES = [r"hai", r"hain", r"है", r"हूँ", r"हूं", r"आहे", r"আমি", r"হয়", r"ஆகும்", r"ఉంది"]


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = "".join(_DIGITS.get(ch, ch) for ch in text)
    text = text.lower()
    text = re.sub(r"[।॥,!?;:\"'()\[\]]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _is_latin(s: str) -> bool:
    return all(ord(c) < 0x250 for c in s)


def _contains(text: str, kw: str) -> bool:
    kw = kw.lower()
    if not kw:
        return False
    if _is_latin(kw):
        return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text) is not None
    return kw in text


def is_skip(text: str) -> bool:
    n = normalize(text)
    return n in ("0", "skip") or any(_contains(n, w) for w in SKIP_WORDS)


def is_restart(text: str) -> bool:
    n = normalize(text)
    return n in RESTART_WORDS


def _keywords(slot: str, key: str) -> list[str]:
    kws = list(LEXICON.get(slot, {}).get(key, []))
    labels = OPTIONS.get(slot, {}).get(key, {})
    for label in labels.values():
        kws.append(label)
        kws.extend(p.strip() for p in re.split(r"[/&,()]| और | व | ও ", label) if len(p.strip()) >= 3)
    if slot == "state":
        kws.extend(catalog.states()[key]["names"])
    return kws


def slot_options(slot: str) -> list[str]:
    if slot == "state":
        return list(catalog.states().keys())
    return list(OPTIONS.get(slot, {}).keys())


def parse_number(text: str) -> int | None:
    n = normalize(text)
    m = re.search(r"\b(\d{1,3})\b", n)
    if m:
        return int(m.group(1))
    words = n.split()
    for i, w in enumerate(words):
        if w in TENS_EN:
            val = TENS_EN[w]
            if i + 1 < len(words) and NUMBER_WORDS.get(words[i + 1], 0) < 10:
                val += NUMBER_WORDS.get(words[i + 1], 0)
            return val
        if w in AGE_WORDS:
            return AGE_WORDS[w]
    for w in words:
        if w in NUMBER_WORDS:
            return NUMBER_WORDS[w]
    return None


def match_choice(slot: str, text: str, multi: bool = False, min_len: int = 1) -> list[str]:
    """Return option keys matched in text. Numbers select options by position (1-based)."""
    n = normalize(text)
    opts = slot_options(slot)
    if not n:
        return []
    # Pure number(s) -> positional selection (DTMF / "2" / "two" / "2, 5")
    if re.fullmatch(r"[\d\s]+", n) or n in NUMBER_WORDS:
        picks = [int(x) for x in n.split()] if re.fullmatch(r"[\d\s]+", n) else [NUMBER_WORDS[n]]
        chosen = [opts[p - 1] for p in picks if 1 <= p <= len(opts)]
        if chosen:
            return chosen if multi else chosen[:1]
    scored: list[tuple[int, int, str]] = []
    for idx, key in enumerate(opts):
        best = 0
        for kw in _keywords(slot, key):
            if len(kw) >= min_len and _contains(n, normalize(kw)):
                best = max(best, len(kw))
        if best:
            scored.append((best, -idx, key))
    # A specific option ("leg problem") beats a generic one ("no"/"other") mentioned alongside it.
    specific = [s for s in scored if s[2] not in ("none", "other")]
    if specific:
        scored = specific
    scored.sort(reverse=True)
    if not scored:
        return []
    if multi:
        return [k for _, _, k in sorted(scored, key=lambda x: -x[1])]
    return [scored[0][2]]


def extract_name(text: str) -> str | None:
    raw = (text or "").strip()
    if not raw or re.fullmatch(r"[\d\s]+", raw):
        return None
    s = raw
    for p in NAME_PREFIXES:
        s = re.sub(p, " ", s, flags=re.IGNORECASE)
    for p in NAME_SUFFIXES:
        s = re.sub(r"(?<!\w)" + p + r"(?!\w)", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"[^\w\s.ऀ-౿]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    words = s.split()[:3]
    if not words:
        return None
    return " ".join(w[:1].upper() + w[1:] if _is_latin(w) else w for w in words)


def extract_age(text: str) -> int | None:
    v = parse_number(text)
    if v is not None and 14 <= v <= 70:
        return v
    return None


def extract_slot(slot: str, text: str):
    """Extract a value for a specific slot from an utterance. Returns None if not understood."""
    spec = next(s for s in SLOTS if s["key"] == slot)
    if spec["type"] == "number":
        return extract_age(text)
    if slot == "name":
        return extract_name(text)
    if slot in ("district", "local_market"):
        n = re.sub(r"\s+", " ", (text or "").strip(" .।"))
        return n[:60 if slot == "district" else 200] if n and not re.fullmatch(r"[\d\s]+", n) else None
    if slot == "investment":
        amount = parse_amount(text)
        if amount is not None:
            return investment_band(amount)
    matches = match_choice(slot, text, multi=spec["type"] == "multi")
    if not matches:
        return None
    return matches if spec["type"] == "multi" else matches[0]


# Slots that are safe to fill opportunistically from any utterance (low false-positive risk).
_OPPORTUNISTIC = ["education", "state"]
_AGE_CONTEXT = re.compile(r"(years?|yrs|saal|sal|साल|वर्ष|वय|বছর|வயது|ஆண்டு|సంవత్సరాలు|ఏళ్ళు)")


def extract_opportunistic(text: str, filled: dict) -> dict:
    """Pick up extra facts volunteered in a free answer, e.g. 'I am 24 and studied till 10th'."""
    out = {}
    n = normalize(text)
    if "age" not in filled and _AGE_CONTEXT.search(n):
        age = extract_age(n)
        if age:
            out["age"] = age
    if re.fullmatch(r"[\d\s]+", n):
        return out
    for slot in _OPPORTUNISTIC:
        if slot in filled:
            continue
        m = match_choice(slot, n, min_len=4)
        if m:
            out[slot] = m[0]
    return out
