import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction
from django.utils import timezone

from apps.common.middleware import current_request_id

from .models import AuditEvent

REDACT = {"password", "token", "cost_rate", "secret"}
_LOCK_KEY = 7_340_001  # app-wide advisory lock id serialising audit-chain writers
GENESIS = "0" * 64


def _redact(d):
    if d is not None:
        d = json.loads(json.dumps(d, cls=DjangoJSONEncoder))  # dates/UUIDs -> JSON-safe, deep copy
    return _redact_walk(d)


def _redact_walk(d):
    if isinstance(d, dict):
        return {k: ("[redacted]" if k in REDACT else _redact_walk(v)) for k, v in d.items()}
    return d


def _digest(prev, ev):
    payload = json.dumps([prev, str(ev.actor_id), ev.action, ev.object_type, ev.object_id,
                          ev.before, ev.after, ev.correlation_id, ev.created_at.isoformat()],
                         sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def record(actor_id, action, obj_type, obj_id, before=None, after=None):
    """Call inside the same transaction as the change it records."""
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute("SELECT pg_advisory_xact_lock(%s)", [_LOCK_KEY])
        last = AuditEvent.objects.order_by("-id").values_list("hash", flat=True).first() or GENESIS
        ev = AuditEvent(actor_id=actor_id, action=action, object_type=obj_type, object_id=str(obj_id),
                        before=_redact(before), after=_redact(after), correlation_id=current_request_id(),
                        created_at=timezone.now(), prev_hash=last)
        ev.hash = _digest(last, ev)
        ev.save()
        return ev


def verify_chain():
    """Returns the first broken id, or None if the chain is intact."""
    prev = GENESIS
    for ev in AuditEvent.objects.order_by("id").iterator():
        if ev.prev_hash != prev or ev.hash != _digest(prev, ev):
            return ev.id
        prev = ev.hash
    return None
