from django.db import models


class AuditEvent(models.Model):
    """Append-only, hash-chained. UPDATE/DELETE are blocked by a DB trigger (see migration 0002)."""
    id = models.BigAutoField(primary_key=True)  # monotonically increasing = chain order
    created_at = models.DateTimeField()  # set explicitly; part of the hash
    actor_id = models.UUIDField(null=True)
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=64)
    before = models.JSONField(null=True)
    after = models.JSONField(null=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    prev_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64)

    class Meta:
        indexes = [models.Index(fields=["object_type", "object_id", "-created_at"])]
