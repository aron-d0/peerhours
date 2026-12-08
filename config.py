"""Settings, read once from environment variables (.env locally, Railway's
variables in production). Nothing secret is written in the code itself."""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

# load_dotenv() never overrides a variable that is already set, so on
# Railway the dashboard's values win and a stray .env could not leak in.
load_dotenv(BASE_DIR / ".env")


def _flag(name, default="false"):
    """Read a true/false environment variable ("1", "true", "yes" count as true)."""
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    # Signs the session cookie. A missing key in production is a mistake,
    # so we fall back to a random one: everyone just gets logged out on
    # restart instead of the app running with a guessable key.
    SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)

    DATABASE_PATH = os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "peerhours.db"))

    # Nager.Date public holidays (no key needed). Country is the Philippines.
    HOLIDAY_API_URL = os.getenv("HOLIDAY_API_URL", "https://date.nager.at/api/v3/PublicHolidays")
    HOLIDAY_COUNTRY = os.getenv("HOLIDAY_COUNTRY", "PH")
    HOLIDAY_API_TIMEOUT = float(os.getenv("HOLIDAY_API_TIMEOUT", "5"))

    # Seed the database on start-up when it has no users (first deploy).
    AUTO_SEED = _flag("AUTO_SEED", "true")

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _flag("SESSION_COOKIE_SECURE", "false")
    SESSION_COOKIE_NAME = "peerhours_session"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8  # one school day, in seconds

    MAX_CONTENT_LENGTH = 64 * 1024  # a JSON body bigger than 64 KB is never legitimate here
    TESTING = False
