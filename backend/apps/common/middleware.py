import contextvars
import logging
import time
import uuid

from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse

_request_id = contextvars.ContextVar("request_id", default="-")


def current_request_id():
    return _request_id.get()


class RequestIdLogFilter(logging.Filter):
    def filter(self, record):
        record.request_id = _request_id.get()
        return True


class RequestIdMiddleware:
    """Correlation ID per request. Client-supplied values are ignored (log forging)."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        rid = uuid.uuid4().hex
        token = _request_id.set(rid)
        request.request_id = rid
        try:
            response = self.get_response(request)
        finally:
            _request_id.reset(token)
        response["X-Request-ID"] = rid
        return response


class AbsoluteSessionTimeoutMiddleware:
    """Idle timeout is SESSION_COOKIE_AGE (sliding); this enforces the absolute cap."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            started = request.session.get("login_at")
            if started is None or time.time() - started > settings.SESSION_ABSOLUTE_AGE:
                logout(request)
                if request.path.startswith("/api/"):
                    return JsonResponse({"code": "session_expired", "message": "Session expired.",
                                         "field_errors": {}, "request_id": request.request_id}, status=401)
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        r = self.get_response(request)
        r.setdefault("Content-Security-Policy",
                     "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                     "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
        r.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.path.startswith("/api/"):
            r["Cache-Control"] = "no-store"
        return r
