"""Uniform error body: {code, message, field_errors, request_id} (REQUIREMENTS §16)."""
from django.core.exceptions import ObjectDoesNotExist, PermissionDenied as DjPermissionDenied
from django.core.exceptions import ValidationError as DjValidationError
from django.db import IntegrityError
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler

from .middleware import current_request_id


class DomainError(Exception):
    status_code = 400
    code = "invalid"

    def __init__(self, message="Invalid request.", field_errors=None, code=None):
        super().__init__(message)
        self.message, self.field_errors = message, field_errors or {}
        if code:
            self.code = code


class NotFound(DomainError):
    status_code, code = 404, "not_found"


class Forbidden(DomainError):
    status_code, code = 403, "forbidden"


class Conflict(DomainError):
    status_code, code = 409, "conflict"


def _body(code, message, field_errors=None):
    return {"code": code, "message": message, "field_errors": field_errors or {}, "request_id": current_request_id()}


def exception_handler(exc, context):
    if isinstance(exc, DomainError):
        return Response(_body(exc.code, exc.message, exc.field_errors), status=exc.status_code)
    if isinstance(exc, ObjectDoesNotExist):
        return Response(_body("not_found", "Not found."), status=404)
    if isinstance(exc, DjValidationError):  # e.g. malformed UUID in a path: same as not found
        return Response(_body("not_found", "Not found."), status=404)
    if isinstance(exc, DjPermissionDenied):
        return Response(_body("forbidden", "Forbidden."), status=403)
    if isinstance(exc, IntegrityError):
        return Response(_body("conflict", "The request conflicts with existing data."), status=409)
    resp = drf_handler(exc, context)
    if resp is None:
        return None  # Django returns a generic 500; DEBUG is off in prod so no stack trace
    if isinstance(exc, exceptions.ValidationError):
        fe = resp.data if isinstance(resp.data, dict) else {"non_field_errors": resp.data}
        resp.data = _body("validation_error", "Validation failed.", fe)
    else:
        code = getattr(exc, "default_code", "error")
        # authentication failures are 401 not 403 (SessionAuthentication has no auth header)
        if isinstance(exc, exceptions.NotAuthenticated):
            resp.status_code = status.HTTP_401_UNAUTHORIZED
        resp.data = _body(code, str(getattr(exc, "detail", "Error.")))
    return resp
