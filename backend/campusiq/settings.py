import os
import sys
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(key, default=None):
    return os.environ.get(key, default)


def env_bool(key, default=False):
    return str(env(key, default)).strip().lower() in {"1", "true", "yes", "on"}


def env_list(key, default=""):
    return [v.strip() for v in str(env(key, default)).split(",") if v.strip()]


DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "django-insecure-dev-only-key-do-not-use-in-production-0123456789"
    else:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY is required when DJANGO_DEBUG is false.")

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "accounts",
    "academics",
    "attendance",
    "rankings",
    "audit",
    "growth",
    "placements",
    "analytics",
    "ai_engine",
    "reports",
    "messaging.apps.MessagingConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "campusiq.urls"
WSGI_APPLICATION = "campusiq.wsgi.application"
ASGI_APPLICATION = "campusiq.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

if env("DB_ENGINE", "postgres") == "sqlite":
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": env("DB_NAME", "campusiq"),
            "USER": env("DB_USER", "postgres"),
            "PASSWORD": env("DB_PASSWORD", ""),
            "HOST": env("DB_HOST", "localhost"),
            "PORT": env("DB_PORT", "5432"),
            "CONN_MAX_AGE": int(env("DB_CONN_MAX_AGE", "60")),
        }
    }

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

if "test" in sys.argv:  # fast hashing for the test run only; production uses Django's default PBKDF2
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
TESTING = "test" in sys.argv
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage" if (DEBUG or TESTING)
                    else "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework_simplejwt.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "campusiq.pagination.StandardPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_RATES": {"login": env("LOGIN_THROTTLE_RATE", "10/min")},
    "EXCEPTION_HANDLER": "campusiq.exceptions.custom_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

# Business configuration
GROWTH_SCORE_WEIGHTS = {"cgpa_trend": 30, "skills": 25, "projects": 20, "internships": 15, "certifications": 10}
GROWTH_TARGETS = {"skill_points": 12, "projects": 3, "internships": 2, "certifications": 3}
ATTENDANCE_LOW_THRESHOLD = float(env("ATTENDANCE_LOW_THRESHOLD", "75"))
ATTENDANCE_LEAVE_COUNTS_AS_PRESENT = env_bool("ATTENDANCE_LEAVE_COUNTS_AS_PRESENT", False)
ATTENDANCE_CORRECTION_WINDOW_DAYS = int(env("ATTENDANCE_CORRECTION_WINDOW_DAYS", "14"))
RANKING_MIN_GROUP_SIZE = int(env("RANKING_MIN_GROUP_SIZE", "3"))
ACADEMIC_SUPPORT_SGPA_THRESHOLD = float(env("ACADEMIC_SUPPORT_SGPA_THRESHOLD", "5.0"))


# --- AI engine (Phase 3A) ---
AI_MIN_TRAINING_SAMPLES = int(env("AI_MIN_TRAINING_SAMPLES", "40"))
AI_MIN_READINESS_SAMPLES = int(env("AI_MIN_READINESS_SAMPLES", "30"))
AI_RISK_MODEL = env("AI_RISK_MODEL", "logistic")  # logistic | forest
AI_RISK_BLEND_ML = float(env("AI_RISK_BLEND_ML", "0.6"))
AI_RISK_THRESHOLDS = {"high": float(env("AI_RISK_HIGH", "0.6")), "medium": float(env("AI_RISK_MEDIUM", "0.3"))}
AI_LLM_PROVIDER = env("AI_LLM_PROVIDER", "anthropic")  # anthropic | openai (any OpenAI-compatible endpoint)
AI_LLM_API_KEY = env("AI_LLM_API_KEY", "")  # empty => deterministic fallback advisor
AI_LLM_MODEL = env("AI_LLM_MODEL", "")
AI_LLM_BASE_URL = env("AI_LLM_BASE_URL", "")
AI_LLM_TIMEOUT = int(env("AI_LLM_TIMEOUT", "25"))
AI_LLM_MAX_TOKENS = int(env("AI_LLM_MAX_TOKENS", "1400"))
AI_LLM_TEMPERATURE = float(env("AI_LLM_TEMPERATURE", "0.2"))
AI_LLM_MAX_RETRIES = int(env("AI_LLM_MAX_RETRIES", "2"))
AI_LLM_RETRY_BACKOFF = float(env("AI_LLM_RETRY_BACKOFF", "0.5"))
AI_OPENAI_JSON_MODE = env("AI_OPENAI_JSON_MODE", "json_schema")  # json_schema | json_object | none
AI_ADVISOR_COOLDOWN_MINUTES = int(env("AI_ADVISOR_COOLDOWN_MINUTES", "60"))

# --- Email / notifications (Phase 3B) ---
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend" if DEBUG else "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", False)
EMAIL_TIMEOUT = int(env("EMAIL_TIMEOUT", "15"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "CampusIQ <no-reply@example.com>")
SITE_URL = env("SITE_URL", "http://localhost:5173")  # link placed in emails
EMAIL_NOTIFY_KINDS = [k.upper() for k in env_list("EMAIL_NOTIFY_KINDS", "RESULT,LOW_ATTENDANCE,PLACEMENT")]  # add RISK to email faculty/admin alerts
EMAIL_SEND_SYNC = env_bool("EMAIL_SEND_SYNC", False)  # true = also try to send right after commit (small installs without a worker)
EMAIL_MAX_ATTEMPTS = int(env("EMAIL_MAX_ATTEMPTS", "5"))
LOW_ATTENDANCE_ALERT_COOLDOWN_DAYS = int(env("LOW_ATTENDANCE_ALERT_COOLDOWN_DAYS", "7"))
LOW_ATTENDANCE_MIN_SESSIONS = int(env("LOW_ATTENDANCE_MIN_SESSIONS", "4"))
REPORTS_COMPRESS = env_bool("REPORTS_COMPRESS", True)

# --- Production hardening (active when DJANGO_DEBUG=false) ---
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", not DEBUG)
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/$"]  # container health checks speak plain HTTP
if env_bool("TRUST_PROXY_SSL_HEADER", not DEBUG):  # only enable behind a proxy that overwrites X-Forwarded-Proto
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = SECURE_SSL_REDIRECT
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000" if SECURE_SSL_REDIRECT else "0"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", SECURE_HSTS_SECONDS > 0)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "")
CSRF_COOKIE_HTTPONLY = True
WHITENOISE_USE_FINDERS = DEBUG

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"std": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "std"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django.request": {"level": "WARNING"}, "django.security": {"level": "WARNING"}},
}
