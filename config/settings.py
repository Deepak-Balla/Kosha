"""Kosha settings. Everything that changes between machines comes from .env."""
import os
import sys
from pathlib import Path

from . import database
from .keep import kept_secret

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env(path):
    """Read KEY=value lines. Real environment variables win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


_load_env(BASE_DIR / ".env")


def flag(name, default=False):
    return os.environ.get(name, str(default)).lower() in ("1", "true", "yes", "on")


def listed(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


DEBUG = flag("DEBUG", False)
TESTING = "test" in sys.argv
DATA_DIR = Path(os.environ.get("DATA_DIR") or BASE_DIR / "data")       # Kosha's own secrets; a volume in Docker
# Signs sign-in cookies. Set SECRET_KEY yourself, or a random one is made once and kept in the data folder.
SECRET_KEY = os.environ.get("SECRET_KEY") or ("only-for-tests" if TESTING else kept_secret(DATA_DIR, "secret_key.txt"))

ALLOWED_HOSTS = listed("ALLOWED_HOSTS") or ["localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = listed("CSRF_TRUSTED_ORIGINS")
HTTPS = flag("HTTPS")
# Only answering to this computer's own name, so nobody on the internet can be using it.
LOCAL_ONLY = not HTTPS and all(h in ("localhost", "127.0.0.1", "[::1]") for h in ALLOWED_HOSTS)
# Behind a hosting service everyone seems to come from one address. This names the header its edge puts the real one in.
CLIENT_IP_HEADER = os.environ.get("CLIENT_IP_HEADER", "").strip()

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "people",
    "ledger",
    "companion",
]
MIDDLEWARE = [
    "config.middleware.HealthCheck",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.SafetyHeaders",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.AppLock",
    "config.middleware.FinishOnboarding",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "companion.context.everywhere",
    ]},
}]

# --- data
if os.environ.get("DATABASE_URL"):
    DATABASES = {"default": database.from_url(os.environ["DATABASE_URL"])}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "kosha.sqlite3"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REDIS_URL = os.environ.get("REDIS_URL", "")
if REDIS_URL and not TESTING:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": REDIS_URL}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
CELERY_BROKER_URL = REDIS_URL or "memory://"
CELERY_TASK_ALWAYS_EAGER = TESTING or not REDIS_URL   # without Redis, jobs simply run on the spot
CELERY_TASK_IGNORE_RESULT = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TIMEZONE = "UTC"

# --- people
AUTH_USER_MODEL = "people.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "welcome"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# --- ways to sign in (docs/SIGN-IN-SETUP.md). Email and password always work; each of these switches on when its keys are set.
def _key(name):
    return "" if TESTING else os.environ.get(name, "").strip()      # tests never talk to a real service


# Google, straight from Google Cloud
GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET = _key("GOOGLE_CLIENT_ID"), _key("GOOGLE_CLIENT_SECRET")
# Supabase: checks passwords, sends email codes, and can do Google too. The secret key is only used to delete a sign-in.
SUPABASE_URL = _key("SUPABASE_URL").rstrip("/").removesuffix("/rest/v1").removesuffix("/auth/v1")
SUPABASE_PUBLISHABLE_KEY, SUPABASE_SECRET_KEY = _key("SUPABASE_PUBLISHABLE_KEY"), _key("SUPABASE_SECRET_KEY")
# Codes to a mobile number: WhatsApp (Meta's Cloud API) and SMS (Twilio)
WHATSAPP_TOKEN, WHATSAPP_PHONE_ID = _key("WHATSAPP_TOKEN"), _key("WHATSAPP_PHONE_ID")
WHATSAPP_TEMPLATE = os.environ.get("WHATSAPP_TEMPLATE") or "kosha_code"
WHATSAPP_LANGUAGE = os.environ.get("WHATSAPP_LANGUAGE") or "en"
WHATSAPP_API = (os.environ.get("WHATSAPP_API") or "https://graph.facebook.com/v24.0").rstrip("/")
TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM = _key("TWILIO_SID"), _key("TWILIO_TOKEN"), _key("TWILIO_FROM")
# Codes only go to these country codes, so nobody can run up the bill with codes sent abroad.
PHONE_COUNTRY_CODES = [c.lstrip("+") for c in listed("PHONE_COUNTRY_CODES") or ["91"]]
# Shows codes on screen instead of sending them. Only ever on your own computer.
OTP_DEV_MODE = flag("OTP_DEV_MODE") and LOCAL_ONLY and not TESTING
# Shown on the privacy page: who runs this Kosha, and where to write about personal data.
SITE_OWNER, PRIVACY_CONTACT = os.environ.get("SITE_OWNER", "").strip(), os.environ.get("PRIVACY_CONTACT", "").strip()

# --- phone alerts. The key makes itself (companion/push.py); set one only to share it between servers.
VAPID_PRIVATE_KEY = _key("VAPID_PRIVATE_KEY")
VAPID_SUBJECT = os.environ.get("VAPID_SUBJECT", "").strip()

# --- safety
# Browsers share cookies between ports, so Kosha's have their own names: otherwise signing in here would sign you out of
# another Django app on this computer (like Ballava on port 8000), and the other way round.
SESSION_COOKIE_NAME, CSRF_COOKIE_NAME = "kosha_session", "kosha_csrf"
LOCK_AFTER = 5 * 60         # for people who set a PIN: ask for it after this many quiet seconds
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = HTTPS
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if HTTPS:
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
MAX_STATEMENT_BYTES = 10 * 1024 * 1024

# --- words, time, files
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_TZ = True
USE_I18N = False
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
if not DEBUG and not TESTING:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
    }

# --- email: printed to the console until a mail server is set
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend"
EMAIL_PORT = int(os.environ.get("EMAIL_PORT") or 587)
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = flag("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = os.environ.get("EMAIL_FROM") or "Kosha <hello@localhost>"
SITE_URL = (os.environ.get("SITE_URL") or "http://localhost:8001").rstrip("/")

# --- optional AI companion
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
KOSHA_AI_MODEL = os.environ.get("KOSHA_AI_MODEL") or "claude-opus-5-6"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"kosha": {"level": "INFO"}},
}
