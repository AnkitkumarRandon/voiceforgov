import importlib.util
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR.parent / "web"


class Settings:
    def __init__(self) -> None:
        self.db_path = os.getenv("DB_PATH", str(BASE_DIR.parent / "aajeevika.db"))
        self.admin_token = os.getenv("ADMIN_TOKEN", "change-me")
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.llm_model = os.getenv("LLM_MODEL", "claude-opus-5")
        self.llm_enabled = (bool(self.anthropic_api_key) and os.getenv("LLM_DISABLED", "") != "1"
                            and importlib.util.find_spec("anthropic") is not None)
        self.sarvam_api_key = os.getenv("SARVAM_API_KEY", "")
        self.twilio_sid = os.getenv("TWILIO_ACCOUNT_SID", "")
        self.twilio_token = os.getenv("TWILIO_AUTH_TOKEN", "")
        self.public_base_url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")


settings = Settings()
