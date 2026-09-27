"""Channel-agnostic conversational interview engine (slot filling with empathetic turns).

The same engine powers the web/kiosk app, WhatsApp and IVR. Each turn:
 1. understand the utterance (option number / keyword lexicon / optional Gemini extraction),
 2. fill the current slot plus any extra facts the person volunteered,
 3. acknowledge, then ask the next unanswered question,
 4. once complete: save the beneficiary, run the recommender and return explained results.
"""
import re

from . import catalog, db, followups, govdata, jobs, llm, nlu, recommender
from .i18n import DEFAULT_LANG, LANGS, OPTIONS, QUESTIONS, SLOTS, UI, option_label, t

SLOT_SPEC = {s["key"]: s for s in SLOTS}


def options_for(slot: str, lang: str) -> list[dict]:
    if slot == "state":
        return catalog.state_options(lang)
    return [{"key": k, "label": option_label(slot, k, lang)} for k in OPTIONS.get(slot, {})]


def question_payload(slot: str, lang: str) -> dict:
    spec = SLOT_SPEC[slot]
    return {
        "slot": slot,
        "type": spec["type"],
        "optional": spec.get("optional", False),
        "text": t(QUESTIONS, slot, lang),
        "options": options_for(slot, lang),
    }


def _next_slot(profile: dict) -> str | None:
    skipped = set(profile.get("_skipped", []))
    for s in SLOTS:
        if s["key"] in profile or s["key"] in skipped:
            continue
        # e.g. don't ask about start-up money when the person only wants a salaried job
        if any(profile.get(k) == v for k, v in s.get("skip_if", {}).items()):
            continue
        return s["key"]
    return None


def _clean_profile(profile: dict) -> dict:
    return {k: v for k, v in profile.items() if not k.startswith("_")}


def pick_language(text: str) -> str | None:
    n = nlu.normalize(text)
    codes = list(LANGS)
    if re.fullmatch(r"\d", n) and 1 <= int(n) <= len(codes):
        return codes[int(n) - 1]
    if n in LANGS:
        return n
    aliases = {"hindi": "hi", "english": "en", "marathi": "mr", "bengali": "bn", "bangla": "bn", "tamil": "ta", "telugu": "te"}
    for word, code in aliases.items():
        if word in n:
            return code
    for code, meta in LANGS.items():
        if meta["name"].lower() in n:
            return code
    return None


def _reply(session: dict, lines: list[str], question: dict | None = None, **extra) -> dict:
    lang = session.get("lang") or DEFAULT_LANG
    return {
        "session_id": session["id"],
        "lang": lang,
        "bcp47": LANGS.get(lang, LANGS[DEFAULT_LANG])["bcp47"],
        "status": session["status"],
        "messages": [l for l in lines if l],
        "question": question,
        "profile": _clean_profile(session.get("profile") or {}),
        "progress": round(100 * sum(1 for s in SLOTS if s["key"] in (session.get("profile") or {})) / len(SLOTS)),
        **extra,
    }


def start(channel: str = "web", lang: str | None = None, channel_ref: str | None = None, phone: str | None = None) -> dict:
    lang = lang if lang in LANGS else None
    session = db.create_session(channel, lang, channel_ref)
    session["profile"] = {"channel": channel}
    if phone:
        session["profile"]["phone"] = phone
    if not lang:
        session["current_slot"] = "_lang"
        db.save_session(session)
        menu = [f"{i + 1}. {m['name']}" for i, m in enumerate(LANGS.values())]
        text = "Namaste! Please choose your language / कृपया अपनी भाषा चुनें:\n" + "\n".join(menu)
        db.log_message(session["id"], "assistant", text)
        return _reply(session, [text], {"slot": "_lang", "type": "choice", "optional": False, "text": text,
                                        "options": [{"key": k, "label": m["name"]} for k, m in LANGS.items()]})
    session["profile"]["lang"] = lang
    return _ask_first(session)


def _ask_first(session: dict) -> dict:
    lang = session["lang"]
    slot = _next_slot(session["profile"])
    session["current_slot"] = slot
    db.save_session(session)
    q = question_payload(slot, lang)
    greeting = t(UI, "greeting", lang)
    db.log_message(session["id"], "assistant", f"{greeting} {q['text']}")
    return _reply(session, [greeting, q["text"]], q)


def handle(session_id: str, text: str = "", choice: list[str] | None = None) -> dict:
    session = db.get_session(session_id)
    if session is None:
        raise KeyError(session_id)
    text = (text or "").strip()
    profile = session.get("profile") or {}
    session["profile"] = profile
    if text or choice:
        db.log_message(session_id, "user", text or ",".join(choice or []))

    if text and nlu.is_restart(text) and session["current_slot"] != "_lang" and session["status"] != "active":
        new = start(session["channel"], session.get("lang"), session.get("channel_ref"), profile.get("phone"))
        return new

    # Language selection step (IVR / WhatsApp)
    if session["current_slot"] == "_lang":
        lang = (choice[0] if choice and choice[0] in LANGS else None) or pick_language(text)
        if not lang:
            return _reply(session, ["1-6?"], {"slot": "_lang", "type": "choice", "optional": False, "text": "1-6?",
                                              "options": [{"key": k, "label": m["name"]} for k, m in LANGS.items()]})
        session["lang"] = lang
        profile["lang"] = lang
        return _ask_first(session)

    lang = session.get("lang") or DEFAULT_LANG

    if session["status"] == "completed":
        return _post_completion(session, text, choice)

    slot = session["current_slot"]
    spec = SLOT_SPEC[slot]
    value = None
    # What Gemini contributed this turn (shown in the UI / API so its effect is visible).
    ai_info = {"called": False, "fields": {}, "model": None}
    gemini_ack = None

    if choice:
        valid = set(nlu.slot_options(slot))
        keys = [c for c in choice if c in valid]
        if keys:
            value = keys if spec["type"] == "multi" else keys[0]
        elif slot == "age" and choice[0].isdigit():
            value = nlu.extract_age(choice[0])

    if value is None and text:
        if spec.get("optional") and nlu.is_skip(text):
            profile.setdefault("_skipped", []).append(slot)
        else:
            value = nlu.extract_slot(slot, text)
            extra = {}
            if not re.fullmatch(r"[\d\s]+", nlu.normalize(text)):
                extra = nlu.extract_opportunistic(text, profile)
                ai = llm.extract(text, slot, lang)
                gemini_ack = ai.pop("_ack", None)
                if ai.get("local_demand") and "local_demand" not in profile:
                    profile["local_demand"] = ai.pop("local_demand")
                call = llm.last_call()
                if call:
                    ai_info.update(called=True, model=call["model"])
                if value is None and ai.get(slot) not in (None, []):
                    value = ai[slot]
                    ai_info["fields"][slot] = value
                for k, v in ai.items():
                    if k != slot and k not in profile and k in SLOT_SPEC and k not in extra:
                        extra[k] = v
                        ai_info["fields"][k] = v
            for k, v in extra.items():
                if k != slot and k not in profile:
                    profile[k] = v

    lines: list[str] = []
    if value is None and slot not in profile.get("_skipped", []):
        session["retries"] = session.get("retries", 0) + 1
        if spec.get("optional") and session["retries"] >= 2:
            profile.setdefault("_skipped", []).append(slot)
            session["retries"] = 0
        else:
            db.save_session(session)
            q = question_payload(slot, lang)
            lines = [t(UI, "not_understood", lang), q["text"]]
            db.log_message(session_id, "assistant", " ".join(lines))
            return _reply(session, lines, q, understood=False, ai=ai_info)
    else:
        session["retries"] = 0
        if value is not None:
            profile[slot] = value

    # Empathetic acknowledgement: Gemini's reply to what was actually said, else a fixed phrase.
    if value is not None and gemini_ack:
        lines.append(gemini_ack)
        ai_info["ack"] = True
    elif slot == "name" and profile.get("name"):
        lines.append(t(UI, "ack_name", lang, name=profile["name"]))
    elif slot == "constraint" and profile.get("constraint") not in (None, "none"):
        lines.append(t(UI, "ack_constraint", lang))
    elif value is not None:
        acks = UI["ack"].get(lang) or UI["ack"]["en"]
        lines.append(acks[len(profile) % len(acks)])

    _normalise_district(profile, ai_info)

    nxt = _next_slot(profile)
    if nxt:
        session["current_slot"] = nxt
        db.save_session(session)
        q = question_payload(nxt, lang)
        lines.append(q["text"])
        db.log_message(session_id, "assistant", " ".join(lines))
        return _reply(session, lines, q, understood=True, ai=ai_info)
    return _finalize(session, lines, ai_info)


def _normalise_district(profile: dict, ai_info: dict) -> None:
    """Snap the spoken/typed district to a district with real centres (e.g. 'लखनऊ' -> 'Lucknow')."""
    said = profile.get("district")
    if not said or profile.get("_district_checked") == said or not profile.get("state"):
        return
    state = profile["state"]
    d = catalog.match_district(state, said)
    if d is None and catalog.known_districts(state):
        d = llm.pick_district(said, catalog.state_label(state, "en"), list(catalog.known_districts(state)))
        if d:
            ai_info.setdefault("fields", {})["district"] = d
            ai_info["called"] = True
            ai_info["model"] = ai_info.get("model") or (llm.last_call() or {}).get("model")
    if d:
        profile["district"] = d
    profile["_district_checked"] = profile["district"]


def _finalize(session: dict, lines: list[str], ai_info: dict | None = None) -> dict:
    lang = session["lang"]
    profile = session["profile"]
    clean = _clean_profile(profile)
    bid = db.upsert_beneficiary(clean, session.get("beneficiary_id"))
    recs = jobs.attach(recommender.recommend(clean), clean)
    schemes = recommender.schemes_for(clean, recs)
    db.save_recommendations(bid, recs)
    summary = llm.counsellor_summary(clean, recs, lang)
    ai_info = dict(ai_info or {"called": False, "fields": {}, "model": None})
    if summary:
        ai_info.update(called=True, summary=True, model=(llm.last_call() or {}).get("model"))
    session.update(status="completed", current_slot=None, beneficiary_id=bid, recommendations=recs)
    db.save_session(session)

    name = profile.get("name") or t(UI, "friend", lang)
    lines.append(t(UI, "done", lang, name=name))
    for i, r in enumerate(recs[:3]):
        lines.append(t(UI, "course_line", lang, n=i + 1, title=r["title"], level=r["nsqf_level"],
                       days=r["duration_days"], earn=r["earning_text"]))
    if summary:
        lines.append(summary)
    lines.append(t(UI, "choose_course", lang, n=len(recs)))
    db.log_message(session["id"], "assistant", " ".join(lines))
    return _reply(session, lines, None, done=True, beneficiary_id=bid, recommendations=recs,
                  schemes=schemes, summary=summary, ai=ai_info, ncs_url=jobs.NCS_URL,
                  state_stats=govdata.state_placement(clean.get("state")))


def register_interest(session: dict, index: int, phone: str | None = None) -> dict | None:
    recs = session.get("recommendations") or []
    if not (1 <= index <= len(recs)):
        return None
    r = recs[index - 1]
    bid = session["beneficiary_id"]
    if phone and followups.phone_key(phone):
        session["profile"]["phone"] = phone
        db.save_session(session)
        with db.get_conn() as c:
            c.execute("UPDATE beneficiaries SET phone=?, updated_at=? WHERE id=?", (phone, db.now(), bid))
    centre = r["centres"][0]["id"] if r.get("centres") else None
    e = db.add_enrollment(bid, r["course_id"], centre)
    followups.schedule(bid, e["id"], r["course_id"], centre, session.get("lang") or DEFAULT_LANG)
    return r


def _post_completion(session: dict, text: str, choice: list[str] | None) -> dict:
    lang = session["lang"]
    recs = session.get("recommendations") or []
    idx = None
    if choice and choice[0].isdigit():
        idx = int(choice[0])
    elif text:
        idx = nlu.parse_number(text)
    r = register_interest(session, idx) if idx else None
    if r:
        lines = [t(UI, "interest_saved", lang, title=r["title"]), t(UI, "goodbye", lang)]
    else:
        lines = [t(UI, "choose_course", lang, n=len(recs)), t(UI, "restart_hint", lang)]
    db.log_message(session["id"], "assistant", " ".join(lines))
    return _reply(session, lines, None, done=True, beneficiary_id=session.get("beneficiary_id"),
                  recommendations=recs, schemes=recommender.schemes_for(_clean_profile(session["profile"]), recs),
                  registered=r["course_id"] if r else None)
