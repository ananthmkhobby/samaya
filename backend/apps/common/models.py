import uuid
from django.db import models


class IdempotencyRecord(models.Model):
    """Replay protection for unsafe endpoints (DESIGN §8). Stored per actor+key."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor_id = models.UUIDField()
    key = models.CharField(max_length=100)
    route = models.CharField(max_length=200)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True)
    response_body = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor_id", "key", "route"], name="uniq_idem_actor_key_route")]
