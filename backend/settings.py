"""All runtime configuration, read once from the environment (and backend/.env)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(BACKEND_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


# ── Database ────────────────────────────────────────────────────────────────
# Postgres in production (postgres://… or postgresql://…); SQLite file locally.
DATABASE_URL = env("DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'outpace.db'}")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgres://"):]
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len("postgresql://"):]

# ── Auth ────────────────────────────────────────────────────────────────────
# With no APP_PASSWORD set, the app is open (fine on localhost, never in prod).
APP_PASSWORD = env("APP_PASSWORD")
SESSION_SECRET = env("SESSION_SECRET") or (APP_PASSWORD and f"derived:{APP_PASSWORD}") or "dev-insecure-secret"
SESSION_DAYS = _int("SESSION_DAYS", 14)
COOKIE_SECURE = _bool("COOKIE_SECURE", False)

# ── CORS (only needed when the frontend is served from another origin) ─────
CORS_ORIGINS = [
    o.strip()
    for o in (env("CORS_ORIGINS") or "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]

# ── Email ───────────────────────────────────────────────────────────────────
# EMAIL_PROVIDER: "smtp" (Gmail or any SMTP server) or "sendgrid" (SMTP relay).
EMAIL_PROVIDER = (env("EMAIL_PROVIDER") or ("sendgrid" if env("SENDGRID_API_KEY") else "smtp")).lower()
SMTP_HOST = env("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = _int("SMTP_PORT", 465)
SMTP_USER = env("SMTP_USER")
SMTP_APP_PASSWORD = env("SMTP_APP_PASSWORD")
SENDGRID_API_KEY = env("SENDGRID_API_KEY")
# The From address. Defaults to SMTP_USER; with SendGrid it must be a verified sender.
EMAIL_FROM = env("EMAIL_FROM") or SMTP_USER
# Where prospects' replies go. Should be the inbox Outpace watches over IMAP.
EMAIL_REPLY_TO = env("EMAIL_REPLY_TO") or env("IMAP_USER") or SMTP_USER
SENDGRID_WEBHOOK_TOKEN = env("SENDGRID_WEBHOOK_TOKEN")

# ── Inbox (reply + bounce detection over IMAP) ──────────────────────────────
IMAP_HOST = env("IMAP_HOST", "imap.gmail.com")
IMAP_PORT = _int("IMAP_PORT", 993)
IMAP_USER = env("IMAP_USER") or SMTP_USER
IMAP_PASSWORD = env("IMAP_PASSWORD") or SMTP_APP_PASSWORD
INBOX_LOOKBACK_DAYS = _int("INBOX_LOOKBACK_DAYS", 30)

# ── Scheduler ───────────────────────────────────────────────────────────────
SCHEDULER_ENABLED = _bool("SCHEDULER_ENABLED", True)
FOLLOWUP_CHECK_MINUTES = _int("FOLLOWUP_CHECK_MINUTES", 15)
INBOX_CHECK_MINUTES = _int("INBOX_CHECK_MINUTES", 10)

# ── Frontend build served by FastAPI in production ─────────────────────────
FRONTEND_DIST = Path(env("FRONTEND_DIST") or (BACKEND_DIR.parent / "frontend" / "dist"))
