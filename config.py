"""Application configuration.

All sensitive or environment-specific values (credentials, hosts, ports,
recipient addresses, API keys) are loaded from the ``.env`` file located next
to this module. Defaults are configured for safe local simulation without a
real SMTP or IMAP server.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get_str(name, default=""):
    value = os.getenv(name)
    return value.strip() if value is not None and value.strip() != "" else default


def _get_bool(name, default=False):
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _get_int(name, default):
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer, got {value!r}") from exc


def _resolve_database_url(url):
    """Make relative SQLite paths relative to the project folder instead of the CWD."""
    prefix = "sqlite:///"
    if url.startswith(prefix):
        path = url[len(prefix):]
        if path and path != ":memory:" and not Path(path).is_absolute():
            return prefix + (BASE_DIR / path).as_posix()
    return url


# --- Web server ---------------------------------------------------------
FLASK_HOST = _get_str("FLASK_HOST", "127.0.0.1")
FLASK_PORT = _get_int("FLASK_PORT", 5000)
FLASK_DEBUG = _get_bool("FLASK_DEBUG", True)
LOG_LEVEL = _get_str("LOG_LEVEL", "INFO").upper()

# --- Database -----------------------------------------------------------
DATABASE_URL = _resolve_database_url(_get_str("DATABASE_URL", "sqlite:///smtp_router.db"))

# --- Mail account -------------------------------------------------------
EMAIL_USER = _get_str("EMAIL_USER", "router-bot@company.local")
EMAIL_PASS = _get_str("EMAIL_PASS", "")

IMAP_SERVER = _get_str("IMAP_SERVER", "imap.gmail.com")
IMAP_PORT = _get_int("IMAP_PORT", 993)

SMTP_SERVER = _get_str("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = _get_int("SMTP_PORT", 587)
SMTP_USE_SSL = _get_bool("SMTP_USE_SSL", False)

# --- Mail processing ----------------------------------------------------
MAIL_POLLING_ENABLED = _get_bool("MAIL_POLLING_ENABLED", False)
MAIL_POLL_INTERVAL_SECONDS = max(5, _get_int("MAIL_POLL_INTERVAL_SECONDS", 20))
MAIL_DRY_RUN = _get_bool("MAIL_DRY_RUN", True)
DUPLICATE_WINDOW_MINUTES = _get_int("DUPLICATE_WINDOW_MINUTES", 30)

# --- Groq LLM -----------------------------------------------------------
GROQ_API_KEY = _get_str("GROQ_API_KEY", "")
GROQ_MODEL = _get_str("GROQ_MODEL", "qwen/qwen3.8-27b")

# --- Departments --------------------------------------------------------
# Department codes stored in the database and used in the UI.
DEPARTMENTS = ["IT", "HR", "Marketing", "Accounting", "Operations", "General"]
DEFAULT_DEPARTMENT = "General"

DEPARTMENT_EMAILS = {
    dept: _get_str(f"DEPT_EMAIL_{dept.upper()}", f"{dept.lower()}@company.local")
    for dept in DEPARTMENTS
}
DEFAULT_RECIPIENT = _get_str("DEPT_EMAIL_DEFAULT", "support@company.local")


def mail_credentials_configured():
    return bool(EMAIL_USER and EMAIL_PASS)
