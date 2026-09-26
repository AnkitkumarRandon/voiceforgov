"""Optional Claude layer: understands free, code-mixed, dialect speech and writes a short counsellor
summary in the beneficiary's language. Every call has a rule-based fallback, so the app runs
fully offline when ANTHROPIC_API_KEY is not set or the API is unreachable.
"""
import logging
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import catalog
from .config import settings
from .i18n import LANGS, OPTIONS

log = logging.getLogger("aajeevika.llm")

_client = None


def _get_client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=20.0, max_retries=1)
    return _client


def _lit(slot: str):
    return Literal[tuple(OPTIONS[slot].keys())]  # type: ignore[valid-type]


StateKey = Literal[tuple(catalog.states().keys())]  # type: ignore[valid-type]


class Extraction(BaseModel):
    """Facts stated by the beneficiary in this utterance. Leave a field null unless clearly stated."""
    name: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[_lit("gender")] = None
    state: Optional[StateKey] = None
    district: Optional[str] = None
    education: Optional[_lit("education")] = None
    family_occupation: Optional[_lit("family_occupation")] = None
    current_work: Optional[_lit("current_work")] = None
    interests: list[_lit("interests")] = Field(default_factory=list)
    mobility: Optional[_lit("mobility")] = None
    constraint: Optional[_lit("constraint")] = None
    work_pref: Optional[_lit("work_pref")] = None


SYSTEM = (
    "You are the language-understanding step of AAJEEVIKA SAATHI, a voice livelihood assistant for "
    "Scheduled Caste beneficiaries under India's PM-AJAY scheme. Input is a transcribed voice answer that "
    "may be in Hindi, Marathi, Bengali, Tamil, Telugu, English, a local dialect, or code-mixed/romanised. "
    "Map what the person said onto the profile fields. Only fill a field when the utterance clearly states "
    "it; leave everything else null or empty. The question being answered is given for context: a short "
    "answer such as a number or a single word usually answers that question. Option meanings: "
    "education none=no schooling, primary=up to class 5, middle=up to class 8, secondary=class 10, "
    "higher_secondary=class 12. family_occupation is the family's traditional work; current_work is what "
    "the person does now. constraint is a physical or health limitation (standing covers standing long or "
    "lifting). mobility is how far they can travel for work."
)


def extract(utterance: str, current_slot: str | None, lang: str) -> dict:
    """Returns only the fields the model filled. Empty dict on any failure."""
    if not settings.llm_enabled or not utterance.strip():
        return {}
    import anthropic

    try:
        resp = _get_client().messages.parse(
            model=settings.llm_model,
            max_tokens=1024,
            system=SYSTEM,
            output_config={"effort": "low"},
            messages=[{
                "role": "user",
                "content": f"Language selected: {LANGS.get(lang, {}).get('name', lang)}\n"
                           f"Question being answered: {current_slot or 'general'}\n"
                           f"Beneficiary said: {utterance}",
            }],
            output_format=Extraction,
        )
    except anthropic.RateLimitError:
        log.warning("Claude rate limited; using rule-based NLU")
        return {}
    except anthropic.APIStatusError as e:
        log.warning("Claude API error %s; using rule-based NLU", e.status_code)
        return {}
    except anthropic.APIConnectionError:
        log.warning("Claude unreachable; using rule-based NLU")
        return {}
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return {}
    data = resp.parsed_output.model_dump()
    out = {k: v for k, v in data.items() if v not in (None, [], "")}
    if "age" in out and not (14 <= out["age"] <= 70):
        out.pop("age")
    return out


def counsellor_summary(profile: dict, recs: list[dict], lang: str) -> str | None:
    """A warm 3-4 sentence summary in the user's language, spoken at the end of the interview."""
    if not settings.llm_enabled or not recs:
        return None
    import anthropic

    top = "; ".join(f"{r['title']} (NSQF {r['nsqf_level']}, {r['duration_days']} days, Rs {r['earning_text']}/month; "
                    f"why: {', '.join(r['reasons'][:2])}; gaps: {', '.join(r['skill_gaps'][:3])})" for r in recs[:3])
    try:
        resp = _get_client().messages.create(
            model=settings.llm_model,
            max_tokens=1024,
            output_config={"effort": "low"},
            system=("You are a kind livelihood counsellor speaking to a beneficiary with limited literacy. "
                    f"Reply only in {LANGS.get(lang, {}).get('name', 'Hindi')} using simple everyday words, "
                    "3-4 short sentences, no lists, no markdown, suitable to be read aloud. Encourage them, name the "
                    "best-fit training and why, mention the one most important skill to build, and say a coordinator "
                    "will help with enrolment. Do not invent facts beyond what is given."),
            messages=[{"role": "user", "content": f"Profile: {profile}\nTop recommendations: {top}"}],
        )
    except anthropic.APIError as e:
        log.warning("Claude summary failed: %s", type(e).__name__)
        return None
    if resp.stop_reason == "refusal":
        return None
    text = "".join(b.text for b in resp.content if b.type == "text").strip()
    return text or None
