import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None, required=False):
    v = os.environ.get(name, default)
    if required and not v:
        raise RuntimeError(f"Missing required environment variable {name}")
    return v


def env_list(name, default=""):
    return [x.strip() for x in os.environ.get(name, default).split(",") if x.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions",
    "django.contrib.admin", "django.contrib.messages", "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "apps.common", "apps.identity", "apps.organisation", "apps.audit",
    "apps.projects", "apps.workcal", "apps.allocations", "apps.timesheets",
    "apps.approvals", "apps.compliance", "apps.notifications", "apps.assistant", "apps.reports",
]
AUTH_USER_MODEL = "identity.User"
SILENCED_SYSTEM_CHECKS = ["auth.E003"]  # email uniqueness is enforced case-insensitively by a Lower() constraint

MIDDLEWARE = [
    "apps.common.middleware.RequestIdMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",   # serves collected admin static files; nothing else
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.common.middleware.AbsoluteSessionTimeoutMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.common.middleware.SecurityHeadersMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages"]},
}]

DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": env("POSTGRES_DB", required=True),
    "USER": env("POSTGRES_USER", required=True),
    "PASSWORD": env("POSTGRES_PASSWORD", required=True),
    "HOST": env("DB_HOST", "db"),
    "PORT": int(env("DB_PORT", "5432")),
    "CONN_MAX_AGE": 60,
    "CONN_HEALTH_CHECKS": True,
    # bound runaway queries on web workers (milliseconds)
    "OPTIONS": {"options": "-c statement_timeout=30000"},
}}

# Argon2id first; PBKDF2 kept only so legacy hashes can be verified/upgraded.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + x}
    for x in ["UserAttributeSimilarityValidator", "MinimumLengthValidator",
              "CommonPasswordValidator", "NumericPasswordValidator"]
] 
AUTH_PASSWORD_VALIDATORS[1]["OPTIONS"] = {"min_length": 12}

TIME_ZONE = env("TIME_ZONE", "Asia/Kolkata")
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "static"
os.makedirs(STATIC_ROOT, exist_ok=True)       # WhiteNoise warns if the directory is missing at start-up
STORAGES = {"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
            "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Sessions: server-side, idle timeout 30 min (sliding), absolute 12 h.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_ABSOLUTE_AGE = 12 * 60 * 60
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_NAME = "samaya_sid"

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024  # 1 MB request bodies

LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_SECONDS = 15 * 60

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "apps.common.errors.exception_handler",
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"user": "300/min", "login": "10/min"},
    "UNAUTHENTICATED_USER": None,
}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

LOGGING = {
    "version": 1, "disable_existing_loggers": False,
    "filters": {"request_id": {"()": "apps.common.middleware.RequestIdLogFilter"}},
    "formatters": {"json": {"format": '{"t":"%(asctime)s","lvl":"%(levelname)s","rid":"%(request_id)s","logger":"%(name)s","msg":"%(message)s"}'}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["request_id"]}},
    "root": {"handlers": ["console"], "level": "INFO"},
}

# Celery: Redis is a disposable broker only; all authoritative state is in PostgreSQL (outbox, notifications).
CELERY_BROKER_URL = env("REDIS_URL", "redis://redis:6379/0")
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 300
CELERY_BROKER_TRANSPORT_OPTIONS = {"visibility_timeout": 3600}
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_BEAT_SCHEDULE = {
    "reminder-scan": {"task": "apps.compliance.tasks.reminder_scan", "schedule": 900.0},
    "send-outbox": {"task": "apps.compliance.tasks.send_outbox", "schedule": 60.0},
    "leave-sheets": {"task": "apps.compliance.tasks.leave_sheet_generation", "schedule": 3600.0},
    "heartbeat": {"task": "apps.compliance.tasks.heartbeat", "schedule": 60.0},
    "retention-purge": {"task": "apps.compliance.tasks.retention_purge", "schedule": 86400.0},
}
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "localhost")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "samaya@localhost")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env("EMAIL_USE_TLS", "1") == "1"
APP_BASE_URL = env("APP_BASE_URL", "http://localhost:5173")
PASSWORD_RESET_TIMEOUT = 3 * 24 * 3600
CELERY_TASK_ROUTES = {
    "apps.compliance.tasks.reminder_scan": {"queue": "notifications"},
    "apps.compliance.tasks.send_outbox": {"queue": "notifications"},
}
CELERY_TASK_DEFAULT_QUEUE = "default"

# Ask Samaya (assistant). Mock provider needs no credentials; hosted provider needs AI_API_KEY (secret, env only).
AI_ENABLED = env("AI_ENABLED", "1") == "1"
AI_PROVIDER = env("AI_PROVIDER", "mock")           # mock | anthropic
AI_MODEL = env("AI_MODEL", "claude-haiku-5-5")
AI_API_KEY = env("AI_API_KEY", "")
AI_TIMEOUT = int(env("AI_TIMEOUT", "20"))
AI_TOKEN_BUDGET = int(env("AI_TOKEN_BUDGET", "1024"))      # max output tokens per call
AI_MAX_INPUT_CHARS = int(env("AI_MAX_INPUT_CHARS", "2000"))
AI_PER_MINUTE = int(env("AI_PER_MINUTE", "20"))
AI_PER_DAY = int(env("AI_PER_DAY", "200"))
CHAT_RETENTION_DAYS = int(env("CHAT_RETENTION_DAYS", "90"))
PROPOSAL_TTL_SECONDS = 600
