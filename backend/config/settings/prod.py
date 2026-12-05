from .base import *  # noqa
from .base import env, SECRET_KEY, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, EMAIL_BACKEND

DEBUG = False
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # only Caddy can reach the api
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_REDIRECT_EXEMPT = [r"^health/"]
CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL", required=True)}}

# Refuse to boot with unsafe production configuration.
if len(SECRET_KEY) < 50 or SECRET_KEY.startswith("django-insecure") or "change" in SECRET_KEY.lower():
    raise RuntimeError("DJANGO_SECRET_KEY is weak or a placeholder")
if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS or "localhost" in ALLOWED_HOSTS:
    raise RuntimeError("ALLOWED_HOSTS must list only real production hosts")
if not CSRF_TRUSTED_ORIGINS or not all(o.startswith("https://") for o in CSRF_TRUSTED_ORIGINS):
    raise RuntimeError("CSRF_TRUSTED_ORIGINS must be set to https:// origins")
if not env("APP_BASE_URL", "").startswith("https://"):
    raise RuntimeError("APP_BASE_URL must be the public https:// URL (used in invitation and reset links)")
if EMAIL_BACKEND.endswith("console.EmailBackend"):  # noqa: F405
    import logging
    logging.getLogger(__name__).warning("EMAIL_BACKEND is console: invitation and reset emails will NOT be delivered")
