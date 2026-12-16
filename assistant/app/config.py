"""App settings, read from environment variables / .env file."""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "assistant.db"
GOOGLE_TOKEN_PATH = DATA_DIR / "google_token.json"
GOOGLE_CLIENT_SECRET_PATH = Path(
    os.getenv("GOOGLE_CLIENT_SECRET_FILE", BASE_DIR / "google_client_secret.json")
)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-5.5")

TIMEZONE = ZoneInfo(os.getenv("TIMEZONE", "Asia/Yangon"))
CURRENCY = os.getenv("CURRENCY", "MMK")
PUBLIC_URL = os.getenv("PUBLIC_URL", "http://localhost:8000")

# How many model <-> tool round trips one user message may take.
MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "10"))
