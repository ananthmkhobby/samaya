import uuid

from django.db import models
from django.db.models import Q


class Holiday(models.Model):
    """Single default org calendar for now; `location` is reserved for per-location calendars."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey("organisation.Organisation", on_delete=models.PROTECT)
    date = models.DateField()
    name = models.CharField(max_length=150)
    location = models.CharField(max_length=60, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organisation", "location", "date"], name="uniq_holiday")]


class LeaveRecord(models.Model):
    """Approved leave only counts when status=approved. A manual timesheet leave entry never creates one."""
    APPROVED, PENDING, CANCELLED = "approved", "pending", "cancelled"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="leave_records")
    date = models.DateField()
    minutes = models.PositiveIntegerField()
    leave_type = models.CharField(max_length=40)
    paid = models.BooleanField(default=True)
    status = models.CharField(max_length=10, default=APPROVED,
                              choices=[(x, x) for x in (APPROVED, PENDING, CANCELLED)])
    source_id = models.CharField(max_length=100, blank=True)
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(minutes__lte=1440), name="leave_minutes_max"),
            models.UniqueConstraint(fields=["employee", "date"], condition=Q(status="approved"), name="uniq_approved_leave_per_day"),
        ]
        indexes = [models.Index(fields=["employee", "date"])]
