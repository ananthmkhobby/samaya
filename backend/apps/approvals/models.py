import uuid

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import F, Q


class TimesheetRevision(models.Model):
    """Immutable snapshot taken at submission (and on approval/reopen). Never updated."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timesheet = models.ForeignKey("timesheets.Timesheet", on_delete=models.PROTECT, related_name="revisions")
    revision = models.PositiveIntegerField()
    kind = models.CharField(max_length=12)                       # submitted | approved
    snapshot = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["timesheet", "revision", "kind"], name="uniq_revision_kind")]


class ApprovalEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timesheet = models.ForeignKey("timesheets.Timesheet", on_delete=models.PROTECT, related_name="events")
    employee = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")
    actor = models.ForeignKey("organisation.Employee", null=True, on_delete=models.PROTECT, related_name="+")  # null = system
    action = models.CharField(max_length=20)
    from_status = models.CharField(max_length=10)
    to_status = models.CharField(max_length=10)
    revision = models.PositiveIntegerField()
    reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [  # no self-approval, enforced by the database as well as the service
            models.CheckConstraint(condition=~(Q(action__in=["approve", "return"]) & Q(actor=F("employee"))), name="no_self_approval"),
        ]
        indexes = [models.Index(fields=["timesheet", "created_at"])]


class Delegation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    manager = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="delegations_given")
    delegate = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="delegations_received")
    effective = DateRangeField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=~Q(manager=F("delegate")), name="delegate_not_self"),
            ExclusionConstraint(name="no_overlap_delegation", expressions=[("manager", RangeOperators.EQUAL),
                                                                          ("delegate", RangeOperators.EQUAL),
                                                                          ("effective", RangeOperators.OVERLAPS)]),
        ]


class PeriodLock(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey("organisation.Organisation", on_delete=models.PROTECT)
    week_start = models.DateField()
    locked_by = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organisation", "week_start"], name="uniq_period_lock")]
