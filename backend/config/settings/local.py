from .base import *  # noqa
import os

DEBUG = os.environ.get("DJANGO_DEBUG") == "1"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
