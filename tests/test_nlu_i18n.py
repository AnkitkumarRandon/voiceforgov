from app import nlu
from app.i18n import LANGS, OPTIONS, QUESTIONS, REASONS, SLOT_KEYS, UI


def test_every_string_translated():
    for slot in SLOT_KEYS:
        assert set(QUESTIONS[slot]) == set(LANGS), slot
    for slot, opts in OPTIONS.items():
        for key, labels in opts.items():
            assert set(labels) == set(LANGS), (slot, key)
    for key, v in list(UI.items()) + list(REASONS.items()):
        assert set(v) == set(LANGS), key


def test_numbers_and_native_digits():
    assert nlu.extract_age("मैं २४ साल का हूँ") == 24
    assert nlu.extract_age("twenty five") == 25
    assert nlu.extract_age("பச்சை") is None
    assert nlu.extract_age("৩০") == 30


def test_positional_choice_like_dtmf():
    assert nlu.extract_slot("education", "4") == "secondary"
    assert nlu.extract_slot("interests", "1 3") == ["electrical", "tailoring"]


def test_dialect_and_multiscript_matching():
    assert nlu.extract_slot("family_occupation", "hum log mochi ka kaam karte the") == "leather"
    assert nlu.extract_slot("family_occupation", "எங்கள் குடும்பம் நெசவு செய்கிறது") == "weaving"
    assert nlu.extract_slot("education", "maine dasvi tak padhai ki, matric pass") == "secondary"
    assert nlu.extract_slot("state", "পশ্চিমবঙ্গ") == "west_bengal"
    assert nlu.extract_slot("work_pref", "मुझे अपना धंधा करना है") == "self"
    assert nlu.extract_slot("constraint", "पैर में दिक्कत है, ज़्यादा चल नहीं पाता") == "locomotor"
    assert set(nlu.extract_slot("interests", "mobile repair and beauty parlour")) == {"mobile_repair", "beauty"}


def test_name_extraction():
    assert nlu.extract_name("my name is ramesh kumar") == "Ramesh Kumar"
    assert nlu.extract_name("मेरा नाम सुनीता है") == "सुनीता"


def test_opportunistic_extraction():
    got = nlu.extract_opportunistic("I am 22 years old and passed 12th in Bihar", {})
    assert got == {"age": 22, "education": "higher_secondary", "state": "bihar"}
    # Short tokens like 'up' must not be read as a state.
    assert "state" not in nlu.extract_opportunistic("I grew up doing farm work", {})
