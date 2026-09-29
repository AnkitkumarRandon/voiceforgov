"""Optional Gemini layer: understands free, code-mixed, dialect speech and writes a short counsellor
summary in the beneficiary's language. Every call has a rule-based fallback, so the app runs
fully offline when no GEMINI_API_KEYS are set or all keys are exhausted.

Multiple API keys are rotated automatically: when a key hits its rate/quota limit (HTTP 429 /
RESOURCE_EXHAUSTED) it is put on cooldown and the next key is used; invalid keys are disabled.
"""
import json
import logging
import re
import threading
import time
from contextlib import contextmanager

import httpx

from . import catalog
from .config import settings
from .i18n import LANGS, OPTIONS, SLOT_KEYS

log = logging.getLogger("aajeevika.llm")

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_COOLDOWN = 60          # seconds, when Google gives no retry hint
DAILY_QUOTA_COOLDOWN = 3600    # re-check hourly once a per-day quota is exhausted


class KeyPool:
    """Thread-safe round-robin pool of API keys. Cooldowns are tracked per (key, model), because
    Gemini rate limits are per model: a key limited on one model can still serve another."""

    def __init__(self, keys: list[str]):
        self._lock = threading.Lock()
        self.keys = list(dict.fromkeys(k.strip() for k in keys if k.strip()))
        self._next = 0
        self._cool_until: dict[tuple[str, str], float] = {}
        self._disabled: set[str] = set()
        self.stats = {k: {"ok": 0, "limited": 0, "errors": 0} for k in self.keys}

    def __len__(self):
        return len(self.keys)

    def candidates(self, model: str) -> list[str]:
        """Usable keys for this model in rotation order, starting after the last one used."""
        now = time.time()
        with self._lock:
            n = len(self.keys)
            order = [self.keys[(self._next + i) % n] for i in range(n)] if n else []
            ready = [k for k in order if k not in self._disabled and self._cool_until.get((k, model), 0) <= now]
            if ready:
                self._next = (self.keys.index(ready[0]) + 1) % n
            return ready

    def mark_ok(self, key: str):
        with self._lock:
            self.stats[key]["ok"] += 1

    def mark_limited(self, key: str, model: str, seconds: float):
        with self._lock:
            self._cool_until[(key, model)] = time.time() + seconds
            self.stats[key]["limited"] += 1
        log.warning("Gemini key %s hit its limit on %s; cooling down %ds, switching key", mask(key), model, seconds)

    def mark_error(self, key: str, disable: bool = False):
        with self._lock:
            self.stats[key]["errors"] += 1
            if disable:
                self._disabled.add(key)
        if disable:
            log.error("Gemini key %s rejected (invalid/forbidden) - disabled", mask(key))

    def status(self) -> list[dict]:
        now = time.time()
        with self._lock:
            out = []
            for k in self.keys:
                cooling = {m: round(t - now) for (kk, m), t in self._cool_until.items() if kk == k and t > now}
                out.append({
                    "key": mask(k),
                    "state": "disabled" if k in self._disabled else ("cooling_down" if cooling else "ready"),
                    "cooling_models": cooling,
                    "retry_in_s": max(cooling.values(), default=0),
                    **self.stats[k],
                })
            return out


def mask(key: str) -> str:
    return f"{key[:4]}…{key[-4:]}" if len(key) > 10 else "****"


pool = KeyPool(settings.gemini_keys)
_last = threading.local()


def last_call() -> dict | None:
    """Model and masked key of the most recent successful Gemini call in this thread."""
    return getattr(_last, "info", None)


class GeminiUnavailable(Exception):
    pass


_budget = threading.local()


@contextmanager
def deadline(until: float):
    """Limit all Gemini calls in this thread to finish before time.monotonic() == until.
    Phone channels must answer within Twilio's ~15 s, so a slow or overloaded Gemini gives way to
    the rule-based understanding instead of making the whole reply time out."""
    prev = getattr(_budget, "until", None)
    _budget.until = until
    try:
        yield
    finally:
        _budget.until = prev


def run_with_deadline(until: float, fn, *args):
    with deadline(until):
        return fn(*args)


def _retry_seconds(resp: httpx.Response) -> float:
    try:
        err = resp.json().get("error", {})
    except ValueError:
        return DEFAULT_COOLDOWN
    msg = err.get("message", "")
    for d in err.get("details", []):
        delay = d.get("retryDelay")
        if delay:
            m = re.match(r"([\d.]+)s", delay)
            if m:
                return max(1.0, float(m.group(1)))
    if re.search(r"per ?day|PerDay|daily", msg, re.IGNORECASE):
        return DAILY_QUOTA_COOLDOWN
    ra = resp.headers.get("retry-after")
    return float(ra) if ra and ra.isdigit() else DEFAULT_COOLDOWN


def generate(body: dict, timeout: float = 20.0, models: list[str] | None = None) -> dict:
    """POST generateContent, rotating across keys, then models. Raises GeminiUnavailable.

    For each model in GEMINI_MODELS: try every ready key; 429 cools that key for that model,
    5xx/overload moves to the next key, 401/403/invalid disables the key, 404 skips the model.
    If no key succeeds on a model, the next model is tried (it has separate quota).
    `models` overrides GEMINI_MODELS (e.g. the text-to-speech models)."""
    if not settings.llm_enabled:
        raise GeminiUnavailable("no Gemini keys configured")
    until = getattr(_budget, "until", None)
    for model in models or settings.gemini_models:
        for key in pool.candidates(model):
            wait = timeout
            if until is not None:
                wait = min(timeout, until - time.monotonic())
                if wait < 1.0:
                    raise GeminiUnavailable("time budget used up")
            try:
                r = httpx.post(f"{API_ROOT}/models/{model}:generateContent", json=body, timeout=wait,
                               headers={"x-goog-api-key": key, "Content-Type": "application/json"})
            except httpx.HTTPError as e:
                log.warning("Gemini network error with key %s: %s", mask(key), e)
                pool.mark_error(key)
                continue
            if r.status_code == 200:
                pool.mark_ok(key)
                _last.info = {"model": model, "key": mask(key)}
                return r.json()
            if r.status_code == 429:
                pool.mark_limited(key, model, _retry_seconds(r))
                continue
            if r.status_code == 404:
                log.warning("Gemini model %s not found; trying next model", model)
                break
            if r.status_code in (401, 403) or (r.status_code == 400 and "API_KEY" in r.text):
                pool.mark_error(key, disable=True)
                continue
            # 500/503: the model is overloaded for everyone, so another key rarely helps - try the next model
            log.warning("Gemini HTTP %s on %s with key %s; trying next model", r.status_code, model, mask(key))
            pool.mark_error(key)
            break
    raise GeminiUnavailable("no Gemini key/model succeeded")


def _text(resp: dict) -> str | None:
    cands = resp.get("candidates") or []
    if not cands or cands[0].get("finishReason") not in (None, "STOP", "MAX_TOKENS"):
        return None
    parts = (cands[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought")).strip() or None


def _enum(values) -> dict:
    return {"type": "STRING", "enum": list(values), "nullable": True}


def extraction_schema() -> dict:
    props = {
        "name": {"type": "STRING", "nullable": True},
        "age": {"type": "INTEGER", "nullable": True},
        "state": _enum(catalog.states().keys()),
        "district": {"type": "STRING", "nullable": True},
        "interests": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(OPTIONS["interests"])}},
        "assets": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(OPTIONS["assets"])}},
        "local_market": {"type": "STRING", "nullable": True},
        "local_demand": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(OPTIONS["interests"])}},
        "ack": {"type": "STRING", "nullable": True},
    }
    for slot in ("gender", "education", "family_occupation", "current_work", "mobility", "constraint", "work_pref",
                 "investment"):
        props[slot] = _enum(OPTIONS[slot].keys())
    return {"type": "OBJECT", "properties": props}


SYSTEM = (
    "You are the language-understanding step of AAJEEVIKA SAATHI, a voice livelihood assistant for "
    "Scheduled Caste beneficiaries under India's PM-AJAY scheme. Input is a transcribed voice answer that "
    "may be in Hindi, Marathi, Bengali, Tamil, Telugu, English, a local dialect, or code-mixed/romanised. "
    "Map what the person said onto the profile fields. Only fill a field when the utterance clearly states "
    "it; leave everything else null or empty. Pay attention to negation (\"no problem with my legs\" means "
    "constraint none). The question being answered is given for context: a short answer such as a number or "
    "a single word usually answers that question. Option meanings: education none=no schooling, "
    "primary=up to class 5, middle=up to class 8, secondary=class 10, higher_secondary=class 12. "
    "family_occupation is the family's traditional work; current_work is what the person does now. "
    "constraint is a physical or health limitation (standing covers standing long or lifting). "
    "mobility is how far they can travel for work. assets are things the family owns; investment is the money "
    "they could arrange to start their own work (small = up to Rs 10,000, medium = Rs 10,000-50,000, "
    "large = more than Rs 50,000). local_market is a short summary of work or businesses in demand near them, "
    "and local_demand maps that onto the interest categories.\n"
    "Also write 'ack': ONE short, warm sentence (max 20 words) in the selected language, replying to what the "
    "person actually said, the way a kind local field worker would - e.g. appreciate a family craft, acknowledge "
    "a difficulty, or encourage an ambition. Use simple everyday words. Do not ask a question, do not repeat "
    "their words back mechanically, and never promise jobs, money or admission. If the answer is unclear, "
    "set ack to null."
)


def extract(utterance: str, current_slot: str | None, lang: str) -> dict:
    """Returns only the fields the model filled. Empty dict on any failure."""
    _last.info = None
    if not settings.llm_enabled or not utterance.strip():
        return {}
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text":
            f"Language selected: {LANGS.get(lang, {}).get('name', lang)}\n"
            f"Question being answered: {current_slot or 'general'}\n"
            f"Beneficiary said: {utterance}"}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                             "responseSchema": extraction_schema(), "maxOutputTokens": 4096},
    }
    try:
        text = _text(generate(body))
        data = json.loads(text) if text else {}
    except GeminiUnavailable as e:
        log.info("Gemini skipped: %s", e)
        return {}
    except ValueError:
        log.warning("Gemini returned invalid JSON")
        return {}
    out = _validate(data)
    info = last_call() or {}
    log.info("Gemini extract [%s via key %s] slot=%s -> %s", info.get("model"), info.get("key"), current_slot, out)
    return out


def _validate(data: dict) -> dict:
    out = {}
    ack = (data or {}).get("ack")
    if isinstance(ack, str) and 0 < len(ack.strip()) <= 200 and "?" not in ack:
        out["_ack"] = ack.strip()
    demand = (data or {}).get("local_demand")
    if isinstance(demand, list):
        vals = [i for i in demand if i in OPTIONS["interests"]]
        if vals:
            out["local_demand"] = vals
    for k, v in (data or {}).items():
        if k not in SLOT_KEYS or v in (None, "", []):
            continue
        if k == "age":
            if isinstance(v, int) and 14 <= v <= 70:
                out[k] = v
        elif k in ("interests", "assets"):
            vals = [i for i in v if i in OPTIONS[k]] if isinstance(v, list) else []
            if vals:
                out[k] = vals
        elif k == "state":
            if v in catalog.states():
                out[k] = v
        elif k in OPTIONS:
            if v in OPTIONS[k]:
                out[k] = v
        elif isinstance(v, str):
            out[k] = v.strip()[:200 if k == "local_market" else 60]
    return out


def pick_district(said: str, state_name: str, districts: list[str]) -> str | None:
    """Which of the known districts did the person mean? Handles other scripts and dialect spellings."""
    if not settings.llm_enabled or not districts or not said.strip():
        return None
    body = {
        "contents": [{"role": "user", "parts": [{"text":
            f"A person in {state_name}, India answered 'Which district do you live in?' with: {said}\n"
            "It may be in Hindi or another Indian script, romanised, misspelt, or name a town/tehsil instead of a district. "
            "Return the district from the list that they mean, or null if you cannot tell."}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "maxOutputTokens": 1024,
                             "responseSchema": {"type": "OBJECT", "properties": {
                                 "district": {"type": "STRING", "enum": districts, "nullable": True}}}},
    }
    try:
        text = _text(generate(body))
        d = json.loads(text).get("district") if text else None
    except (GeminiUnavailable, ValueError, AttributeError):
        return None
    info = last_call() or {}
    log.info("Gemini district [%s]: %r -> %s", info.get("model"), said, d)
    return d if d in districts else None


def counsellor_summary(profile: dict, recs: list[dict], lang: str) -> str | None:
    """A warm 3-4 sentence summary in the user's language, spoken at the end of the interview."""
    if not settings.llm_enabled or not recs:
        return None
    top = "; ".join(f"{r['title']} (NSQF {r['nsqf_level']}, {r['duration_days']} days, Rs {r['earning_text']}/month; "
                    f"why: {', '.join(r['reasons'][:2])}; gaps: {', '.join(r['skill_gaps'][:3])})" for r in recs[:3])
    body = {
        "systemInstruction": {"parts": [{"text":
            "You are a kind livelihood counsellor speaking to a beneficiary with limited literacy. "
            f"Reply only in {LANGS.get(lang, {}).get('name', 'Hindi')} using simple everyday words, "
            "3-4 short sentences, no lists, no markdown, suitable to be read aloud. Encourage them, name the "
            "best-fit training and why, mention the one most important skill to build, and say a coordinator "
            "will help with enrolment. Do not invent facts beyond what is given."}]},
        "contents": [{"role": "user", "parts": [{"text": f"Profile: {profile}\nTop recommendations: {top}"}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 4096},
    }
    try:
        text = _text(generate(body))
    except GeminiUnavailable as e:
        log.info("Gemini summary skipped: %s", e)
        return None
    info = last_call() or {}
    log.info("Gemini summary [%s via key %s]: %s", info.get("model"), info.get("key"), (text or "")[:80])
    return text
