import uuid

from django.db import models
from django.db.models import Q


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="conversations")
    channel = models.CharField(max_length=10, default="web")
    created_at = models.DateTimeField(auto_now_add=True)
    retention_expires_at = models.DateTimeField(db_index=True)


class ChatMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=[(r, r) for r in ("user", "assistant")])
    content = models.TextField()                    # redacted before storage
    events = models.JSONField(default=list)         # server-rendered structured events (proposal cards etc.)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ActionProposal(models.Model):
    """A proposed write. The model can only create these; only a trusted UI call to the gateway can commit one."""
    PROPOSED, AWAITING, EXECUTING, SUCCEEDED, FAILED, EXPIRED, CANCELLED = (
        "proposed", "awaiting_confirmation", "executing", "succeeded", "failed", "expired", "cancelled")
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="proposals")
    conversation = models.ForeignKey(Conversation, null=True, on_delete=models.SET_NULL, related_name="proposals")
    kind = models.CharField(max_length=30)
    payload = models.JSONField()                      # exact normalised payload that will be committed
    payload_hash = models.CharField(max_length=64)
    preview = models.JSONField()                      # what the user saw (server-rendered)
    sheet_id = models.UUIDField(null=True)
    expected_revision = models.PositiveIntegerField(default=0)
    policy_version = models.PositiveIntegerField(default=1)
    blocking = models.BooleanField(default=False)
    required_reason = models.BooleanField(default=False)
    state = models.CharField(max_length=24, default=AWAITING)
    expires_at = models.DateTimeField()
    result = models.JSONField(null=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=~(Q(blocking=True) & Q(state="succeeded")), name="blocked_never_succeeds")]
        indexes = [models.Index(fields=["actor", "state"])]


class ActionExecution(models.Model):
    """One row per confirmed proposal; the unique idempotency key makes double-confirm a no-op (T24)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    proposal = models.OneToOneField(ActionProposal, on_delete=models.PROTECT, related_name="execution")
    idempotency_key = models.CharField(max_length=100)
    outcome = models.CharField(max_length=12)
    result = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AIUsageEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=60)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    outcome = models.CharField(max_length=20)         # ok | timeout | error | malformed | rejected_tool
    created_at = models.DateTimeField(auto_now_add=True)
