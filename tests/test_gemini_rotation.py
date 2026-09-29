import json

import httpx
import pytest

from app import llm
from app.config import gemini_keys_from_env, settings


def ok_response(payload: dict) -> httpx.Response:
    body = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]}}]}
    return httpx.Response(200, json=body)


def limited(delay="7s") -> httpx.Response:
    return httpx.Response(429, json={"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded",
                                               "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}})


@pytest.fixture
def gemini(monkeypatch):
    monkeypatch.setattr(settings, "llm_enabled", True)
    monkeypatch.setattr(settings, "gemini_models", ["m1", "m2"])
    pool = llm.KeyPool(["key-AAAA-1111", "key-BBBB-2222", "key-CCCC-3333"])
    monkeypatch.setattr(llm, "pool", pool)
    calls = []

    def install(responder):
        def fake_post(url, json=None, headers=None, timeout=None):
            key = headers["x-goog-api-key"]
            calls.append((url.split("/models/")[1].split(":")[0], key))
            return responder(url, key)
        monkeypatch.setattr(llm.httpx, "post", fake_post)
    return pool, calls, install


def test_switches_key_when_limit_hit(gemini):
    pool, calls, install = gemini
    install(lambda url, key: limited() if key == "key-AAAA-1111" else ok_response({"family_occupation": "pottery"}))
    assert llm.extract("mitti ke bartan", "family_occupation", "hi") == {"family_occupation": "pottery"}
    assert [k for _, k in calls] == ["key-AAAA-1111", "key-BBBB-2222"]
    states = {s["key"]: s for s in pool.status()}
    assert states["key-…1111"]["state"] == "cooling_down" and 0 < states["key-…1111"]["cooling_models"]["m1"] <= 7
    # The limited key is skipped on the next call; rotation continues with the others.
    calls.clear()
    llm.extract("mitti", "family_occupation", "hi")
    assert "key-AAAA-1111" not in [k for _, k in calls]


def test_round_robin_spreads_load(gemini):
    pool, calls, install = gemini
    install(lambda url, key: ok_response({}))
    for _ in range(3):
        llm.extract("hello", "name", "en")
    assert [k for _, k in calls] == ["key-AAAA-1111", "key-BBBB-2222", "key-CCCC-3333"]


def test_invalid_key_disabled_and_all_limited_falls_back(gemini):
    pool, calls, install = gemini
    install(lambda url, key: httpx.Response(400, json={"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT",
                                                                  "details": [{"reason": "API_KEY_INVALID"}]}})
            if key == "key-AAAA-1111" else limited("30s"))  # limited on every model
    assert llm.extract("x", "age", "en") == {}          # rule-based fallback, no crash
    states = [s["state"] for s in pool.status()]
    assert states == ["disabled", "cooling_down", "cooling_down"]
    calls.clear()
    assert llm.extract("x", "age", "en") == {}
    assert calls == []                                   # nothing usable -> no network calls


def test_daily_quota_long_cooldown(gemini):
    pool, _, install = gemini
    install(lambda url, key: httpx.Response(429, json={"error": {"message": "Quota exceeded for GenerateRequestsPerDay"}})
            if key == "key-AAAA-1111" else ok_response({}))
    llm.extract("x", "age", "en")
    assert pool.status()[0]["retry_in_s"] > 3000


def test_unknown_model_falls_back_to_next(gemini):
    pool, calls, install = gemini
    install(lambda url, key: httpx.Response(404, json={}) if "/models/m1:" in url else ok_response({"age": 30}))
    assert llm.extract("thirty", "age", "en") == {"age": 30}
    assert [m for m, _ in calls] == ["m1", "m2"]


def test_output_is_validated(gemini):
    _, _, install = gemini
    install(lambda url, key: ok_response({"age": 200, "education": "phd", "interests": ["solar", "hacking"], "state": "bihar"}))
    assert llm.extract("x", "age", "en") == {"interests": ["solar"], "state": "bihar"}


def test_keys_from_env(monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith("GEMINI_API_KEY"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("GEMINI_API_KEYS", "a1, b2\nc3")
    monkeypatch.setenv("GEMINI_API_KEY_2", "e5")
    monkeypatch.setenv("GEMINI_API_KEY_1", "d4")
    monkeypatch.setenv("GEMINI_API_KEY", "a1")
    assert gemini_keys_from_env() == ["a1", "b2", "c3", "d4", "e5"]


def test_limited_on_one_model_uses_next_model(gemini):
    """Quota is per model: when every key is limited on m1, the same keys are used on m2."""
    pool, calls, install = gemini
    install(lambda url, key: limited("20s") if "/models/m1:" in url else ok_response({"age": 41}))
    assert llm.extract("41", "age", "en") == {"age": 41}
    assert [m for m, _ in calls] == ["m1", "m1", "m1", "m2"]
    calls.clear()
    llm.extract("41", "age", "en")
    assert [m for m, _ in calls] == ["m2"]  # m1 is cooling for all keys, skipped without a request


def test_overloaded_503_moves_on_without_pausing_key(gemini):
    pool, calls, install = gemini
    install(lambda url, key: httpx.Response(503, json={"error": {"status": "UNAVAILABLE"}})
            if key == "key-AAAA-1111" else ok_response({"age": 33}))
    assert llm.extract("33", "age", "en") == {"age": 33}
    assert pool.status()[0]["state"] == "ready"  # overload is transient, key not paused


def test_503_skips_to_next_model_instead_of_every_key(gemini):
    """An overloaded model is overloaded for all keys: don't burn time trying each one."""
    pool, calls, install = gemini
    install(lambda url, key: httpx.Response(503) if "/models/m1:" in url else ok_response({"age": 50}))
    assert llm.extract("50", "age", "en") == {"age": 50}
    assert [m for m, _ in calls] == ["m1", "m2"]


def test_deadline_stops_gemini_and_rules_take_over(gemini):
    import time

    pool, calls, install = gemini
    install(lambda url, key: ok_response({"age": 60}))
    with llm.deadline(time.monotonic() + 0.5):  # less than the 1 s minimum per call
        assert llm.extract("60", "age", "en") == {}
    assert calls == []
    assert llm.run_with_deadline(time.monotonic() + 30, llm.extract, "60", "age", "en") == {"age": 60}
