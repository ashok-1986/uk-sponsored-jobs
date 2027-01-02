"""Settings for every environment, driven by environment variables (see .env.example)."""

import os
import sys
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured
from django.utils.csp import CSP

BASE_DIR = Path(__file__).resolve().parent.parent

APP_ENV = os.environ.get("APP_ENV", "dev")
if APP_ENV not in {"dev", "test", "prod"}:
    raise ImproperlyConfigured("APP_ENV must be dev, test or prod")
PROD = APP_ENV == "prod"


def env(name, dev_default=None):
    """Read a setting. In prod every value must be set explicitly."""
    value = os.environ.get(name)
    if value:
        return value
    if PROD or dev_default is None:
        raise ImproperlyConfigured(f"Environment variable {name} is not set")
    return dev_default


DEBUG = os.environ.get("DEBUG") == "1"
if PROD and DEBUG:
    raise ImproperlyConfigured("DEBUG must be off in prod")

SECRET_KEY = env("SECRET_KEY", "insecure-dev-key-never-use-in-prod")
INVITE_CODE = os.environ.get("INVITE_CODE", "").strip()  # optional in every environment: empty leaves sign-up open
# Off until a person has reviewed the roles. Off means no quiz pages and no links to them.
# AI tips on the CV check. No key or no model means keyword matching only. Never point this at a free tier.
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "").strip() or "https://api.together.xyz/v1"
LLM_API_KEY = os.environ.get("LLM_API_KEY", "").strip()
LLM_MODEL = os.environ.get("LLM_MODEL", "").strip()
# Invited sign-ups get every tool free. Set to 0 to end that; no account is deleted.
BETA_GRANTS = os.environ.get("BETA_GRANTS", "").strip().lower() not in {"0", "false", "no"}
QUIZ_ENABLED = os.environ.get("QUIZ_ENABLED", "").strip().lower() in {"1", "true", "yes"}
# For fun only, and off unless switched on.
NUMEROLOGY_ENABLED = os.environ.get("NUMEROLOGY_ENABLED", "").strip().lower() in {"1", "true", "yes"}

# On unless set to "0": the self-entered term-time hours on the dashboard, shortlist and part-time page.
HOURS_TRACKER_ENABLED = os.environ.get("HOURS_TRACKER_ENABLED", "1").strip() != "0"
# On unless set to "0": saved employers with a status and a next-step note.
SAVED_EMPLOYERS_ENABLED = os.environ.get("SAVED_EMPLOYERS_ENABLED", "1").strip() != "0"
# On unless set to "0": "why this fits", priority actions and the ticked preparation checklist.
NEXT_ACTIONS_ENABLED = os.environ.get("NEXT_ACTIONS_ENABLED", "1").strip() != "0"
# On unless set to "0": salary minimums from data/pay on role cards, employer pages and the pay check.
PAY_CHECK_ENABLED = os.environ.get("PAY_CHECK_ENABLED", "1").strip() != "0"
# On unless set to "0": university, cities to move to and graduation month on the profile.
PROFILE_EXTRAS_ENABLED = os.environ.get("PROFILE_EXTRAS_ENABLED", "1").strip() != "0"
# OFF unless set to "1": nothing runs send_alerts on a schedule yet, so students are not asked to opt in.
ALERTS_ENABLED = os.environ.get("ALERTS_ENABLED", "0").strip() == "1"
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")  # for links in emails sent from a command
ALLOWED_HOSTS = env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
# Render sets this to the service's own *.onrender.com host, handy for a smoke test before DNS.
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "accounts",
    "sponsors",
    "jobs",
    "disciplines",
    "legal",
    "reference",
    "billing",
    "free_tools",
    "quiz",
]

FILE_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024  # a CV is never spooled to disk
MAX_REQUEST_BYTES = 6 * 1024 * 1024  # a CV is capped at 5 MB in jobs/views/cv.py; the rest is form overhead

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    *(["whitenoise.middleware.WhiteNoiseMiddleware"] if PROD else []),
    # The header layers wrap the limiter, so even its 413 carries them.
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "config.middleware.permissions_policy",
    # Before anything parses the request body (CsrfViewMiddleware does).
    "config.middleware.limit_request_size",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Deny by default: a page is public only if its view says @login_not_required.
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "builtins": ["config.templatetags"],
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "reference.legal.context",
            ],
        },
    },
]

# PRD 2.1: the web process uses Neon's pooled URL (DATABASE_URL); worker commands use the
# direct URL (DIRECT_DATABASE_URL) because a pooler cannot run migrations or bulk loads.
# Without DATABASE_URL the DB_* variables below point at a local Postgres.
_WORKER_COMMANDS = {
    "migrate", "makemigrations", "test", "createsuperuser",
    "ingest_register", "match_companies_house", "load_soc", "load_roles", "load_pay",
}
_db_url = os.environ.get("DATABASE_URL")
if sys.argv[1:2] and sys.argv[1] in _WORKER_COMMANDS and os.environ.get("DIRECT_DATABASE_URL"):
    _db_url = os.environ["DIRECT_DATABASE_URL"]

if _db_url:
    _u = urlsplit(_db_url)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": _u.path.lstrip("/"),
            "USER": unquote(_u.username or ""),
            "PASSWORD": unquote(_u.password or ""),
            "HOST": _u.hostname,
            "PORT": _u.port or 5432,
            # sslmode / channel_binding etc. come straight from the Neon connection string.
            "OPTIONS": {"sslmode": "require", **dict(parse_qsl(_u.query))},
            # Behind Neon's pooler a connection is not ours to keep or to hold a cursor on.
            "CONN_MAX_AGE": 0,
            "DISABLE_SERVER_SIDE_CURSORS": True,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "portal"),
            "USER": env("DB_USER", "portal"),
            "PASSWORD": env("DB_PASSWORD", "portal"),
            # 127.0.0.1, not localhost: Windows tries IPv6 first and stalls (Docker binds IPv4 only).
            "HOST": env("DB_HOST", "127.0.0.1"),
            "PORT": env("DB_PORT", "5432"),
            "CONN_MAX_AGE": 60,
        }
    }
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Auth
AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "account"
LOGOUT_REDIRECT_URL = "home"
PASSWORD_RESET_TIMEOUT = 60 * 60

# Sessions and cookies (PLAN.md A7): idle timeout, refreshed on every request.
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_SECURE = PROD
SESSION_COOKIE_NAME = "__Host-session" if PROD else "session"
CSRF_COOKIE_SECURE = PROD
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_NAME = "__Host-csrftoken" if PROD else "csrftoken"

# Security headers
SECURE_SSL_REDIRECT = PROD
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365 if PROD else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = PROD
# HSTS preload is hard to undo and needs a chosen domain; decide at launch.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
# No JavaScript anywhere, so scripts are blocked outright.
SECURE_CSP = {
    "default-src": [CSP.NONE],
    "script-src": [CSP.SELF],  # our own files only: no inline scripts, no third-party hosts
    "style-src": [CSP.SELF],
    "font-src": [CSP.SELF],  # fonts are our own files in static/fonts
    "img-src": [CSP.SELF],
    # The buy button posts here, then follows our redirect to SumUp; the browser checks that hop too.
    "form-action": [CSP.SELF, "https://checkout.sumup.com"],
    "frame-ancestors": [CSP.NONE],
    "base-uri": [CSP.NONE],
}
BEHIND_TLS_PROXY = os.environ.get("BEHIND_TLS_PROXY") == "1"
if BEHIND_TLS_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Static files
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if PROD
        else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

# Email (PLAN.md A10). Tests swap in the in-memory backend automatically.
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@localhost")
if PROD:
    # Resend over HTTPS: Render's free plan blocks the SMTP ports (25, 465, 587).
    EMAIL_BACKEND = "anymail.backends.resend.EmailBackend"
    ANYMAIL = {"RESEND_API_KEY": env("RESEND_API_KEY"), "REQUESTS_TIMEOUT": 10}  # a hung API call must not stall the page
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Worker downloads and reports (gitignored).
DATA_DIR = BASE_DIR / "var"
REPORTS_DIR = BASE_DIR / "reports"

# Employers whose public job boards are read weekly (jobs/management/commands/ingest_vacancies.py).
# "board" is the name in the board's public URL; "name" is the employer's legal name; "company_number"
# is optional and links roles to the company page. Example:
#   "greenhouse": [{"board": "examplecorp", "name": "Example Corp Ltd", "company_number": "01234567"}],
# An RSS or Atom feed also needs its "url"; "board" is then any short label:
#   "rss": [{"board": "example", "url": "https://example.com/jobs.xml", "name": "Example Ltd"}],
VACANCY_FEEDS = {"greenhouse": [], "lever": [], "ashby": [], "rss": []}

# SumUp (merchant of record)
SUMUP_API_KEY = env("SUMUP_API_KEY", "")
SUMUP_MERCHANT_CODE = env("SUMUP_MERCHANT_CODE", "")

# Gemini (CV skills). Optional until the AI features ship: with no key or model the call refuses.
# The limits below are starting values to confirm. The real spend cap is the one set on the key at Google.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "")
GEMINI_THINKING_BUDGET = int(os.environ.get("GEMINI_THINKING_BUDGET") or "0")  # 0 = off; must suit the model; empty means default
GEMINI_MAX_INPUT_CHARS = 8000
GEMINI_MAX_OUTPUT_TOKENS = 1000
GEMINI_USER_DAILY_CALLS = 5
GEMINI_DAILY_CALL_CAP = 200
GEMINI_TIMEOUT_SECONDS = 20

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/London"
USE_I18N = False
USE_TZ = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
