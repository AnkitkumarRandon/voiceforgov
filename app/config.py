import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR.parent / "web"


def load_dotenv(path: Path = BASE_DIR.parent / ".env") -> None:
    """Minimal .env loader (KEY=VALUE lines). Real environment variables take precedence."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _split(v: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,\s]+", v or "") if x.strip()]


def gemini_keys_from_env() -> list[str]:
    """GEMINI_API_KEYS=key1,key2,... plus GEMINI_API_KEY and GEMINI_API_KEY_1..GEMINI_API_KEY_N."""
    keys = _split(os.getenv("GEMINI_API_KEYS", "")) + _split(os.getenv("GEMINI_API_KEY", ""))
    numbered = sorted((k for k in os.environ if re.fullmatch(r"GEMINI_API_KEY_\d+", k)), key=lambda k: int(k.rsplit("_", 1)[1]))
    keys += [os.environ[k].strip() for k in numbered if os.environ[k].strip()]
    return list(dict.fromkeys(keys))


class Settings:
    def __init__(self) -> None:
        load_dotenv()
        self.db_path = os.getenv("DB_PATH", str(BASE_DIR.parent / "aajeevika.db"))
        self.admin_token = os.getenv("ADMIN_TOKEN", "change-me")
        self.gemini_keys = gemini_keys_from_env()
        self.gemini_models = _split(os.getenv("GEMINI_MODELS", "gemini-flash-latest,gemini-flash-lite-latest,gemini-2.5-flash"))
        self.llm_enabled = bool(self.gemini_keys) and os.getenv("LLM_DISABLED", "") != "1"
        self.sarvam_api_key = os.getenv("SARVAM_API_KEY", "")
        self.twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self.twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        # Optional: sender for automatic follow-ups ("+1415..." for SMS or "whatsapp:+1415..." for WhatsApp)
        self.twilio_from = os.getenv("TWILIO_FROM", "")
        self.public_base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
        # Caller ID for outbound IVR demo calls ("Call me"), e.g. your Twilio trial number
        self.twilio_voice_from = os.getenv("TWILIO_VOICE_FROM", "")
        # Reject webhook calls without a valid X-Twilio-Signature (on when TWILIO_AUTH_TOKEN is set)
        self.twilio_validate = bool(self.twilio_token) and os.getenv("TWILIO_VALIDATE", "1") != "0"
        self.production = os.getenv("APP_ENV", "").lower() == "production"


settings = Settings()
