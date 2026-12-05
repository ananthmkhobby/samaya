import functools
import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, transaction
from rest_framework.response import Response

from .errors import Conflict, DomainError
from .models import IdempotencyRecord


def idempotent(view_method):
    """Decorator for APIView methods. Requires `Idempotency-Key` header (8-100 chars).

    The first call executes and stores the response; replays return the stored response;
    the same key with a different body is rejected (409)."""
    @functools.wraps(view_method)
    def wrapper(self, request, *args, **kwargs):
        key = request.headers.get("Idempotency-Key", "")
        if not (8 <= len(key) <= 100):
            raise DomainError("Idempotency-Key header (8-100 chars) is required.", code="idempotency_key_required")
        body_hash = hashlib.sha256(json.dumps(request.data, sort_keys=True, default=str).encode()).hexdigest()
        route = request.path[:200]
        try:
            with transaction.atomic():
                rec = IdempotencyRecord.objects.create(
                    actor_id=request.user.id, key=key, route=route, request_hash=body_hash)
        except IntegrityError:
            rec = IdempotencyRecord.objects.get(actor_id=request.user.id, key=key, route=route)
            if rec.request_hash != body_hash:
                raise Conflict("Idempotency-Key reused with a different request.", code="idempotency_mismatch")
            if rec.response_status is None:
                raise Conflict("A request with this key is still in progress.", code="idempotency_in_progress")
            return Response(rec.response_body, status=rec.response_status)
        try:
            resp = view_method(self, request, *args, **kwargs)
        except Exception:
            rec.delete()  # failed requests may be retried with the same key
            raise
        if resp.status_code < 500:
            rec.response_status = resp.status_code
            rec.response_body = json.loads(json.dumps(resp.data, cls=DjangoJSONEncoder))
            rec.save(update_fields=["response_status", "response_body"])
        else:
            rec.delete()
        return resp
    return wrapper
