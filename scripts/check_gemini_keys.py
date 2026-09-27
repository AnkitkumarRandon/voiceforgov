"""Check every configured Gemini key: is it valid, which models does it see, is it rate-limited?

Usage:  python scripts/check_gemini_keys.py        (reads GEMINI_API_KEYS / .env)
"""
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import settings  # noqa: E402
from app.llm import API_ROOT, mask  # noqa: E402

if not settings.gemini_keys:
    sys.exit("No keys found. Set GEMINI_API_KEYS=key1,key2,... in .env or the environment.")

print(f"Models to try (in order): {settings.gemini_models}\n")
for key in settings.gemini_keys:
    h = {"x-goog-api-key": key}
    try:
        r = httpx.get(f"{API_ROOT}/models", headers=h, params={"pageSize": 200}, timeout=20)
    except httpx.HTTPError as e:
        print(f"{mask(key)}  network error: {e}")
        continue
    if r.status_code != 200:
        print(f"{mask(key)}  INVALID ({r.status_code}): {r.text[:120]}")
        continue
    names = [m["name"].removeprefix("models/") for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    flash = [n for n in names if "flash" in n]
    usable = [m for m in settings.gemini_models if m in names]
    t = httpx.post(f"{API_ROOT}/models/{(usable or settings.gemini_models)[0]}:generateContent", headers=h, timeout=30,
                   json={"contents": [{"parts": [{"text": "Reply with OK"}]}]})
    state = {200: "OK", 429: "RATE-LIMITED right now (other models may still work)",
             503: "Google overloaded (temporary, not your key) - app will use another key/model"}.get(
        t.status_code, f"HTTP {t.status_code}")
    print(f"{mask(key)}  valid | test call: {state} | configured models available: {usable or 'NONE'}")
    print(f"           flash models this key can use: {', '.join(flash[:12])}")
