import uuid

from django.db import models
from django.db.models import Q


class Timesheet(models.Model):
    DRAFT, SUBMITTED, RETURNED, APPROVED, LOCKED, REOPENED = "draft", "submitted", "returned", "approved", "locked", "reopened"
    EDITABLE = (DRAFT, RETURNED, REOPENED)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="timesheets")
    week_start = models.DateField()
    status = models.CharField(max_length=10, default=DRAFT,
                              choices=[(x, x) for x in (DRAFT, SUBMITTED, RETURNED, APPROVED, LOCKED, REOPENED)])
    revision = models.PositiveIntegerField(default=1)
    remarks = models.CharField(max_length=500, blank=True)
    exempt = models.BooleanField(default=False)                  # full-week approved absence: no manual submission needed
    source = models.CharField(max_length=10, default="employee")  # employee | system
    original_deadline = models.DateTimeField(null=True, blank=True)
    effective_deadline = models.DateTimeField(null=True, blank=True)
    correction_due = models.DateTimeField(null=True, blank=True)
    policy_version = models.PositiveIntegerField(default=1)
    first_submitted_at = models.DateTimeField(null=True, blank=True)
    latest_submitted_at = models.DateTimeField(null=True, blank=True)
    late = models.BooleanField(null=True)                        # first submission after effective deadline
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["employee", "week_start"], name="uniq_timesheet_employee_week")]
        indexes = [models.Index(fields=["status", "week_start"])]


class TimeEntry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    timesheet = models.ForeignKey(Timesheet, on_delete=models.CASCADE, related_name="entries")
    work_date = models.DateField()
    task = models.ForeignKey("projects.Task", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    activity = models.ForeignKey("projects.ActivityType", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    minutes = models.PositiveIntegerField()
    remarks = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(minutes__lte=1440), name="entry_minutes_max"),
            models.CheckConstraint(condition=(Q(task__isnull=False, activity__isnull=True) | Q(task__isnull=True, activity__isnull=False)),
                                   name="entry_task_xor_activity"),
            models.UniqueConstraint(fields=["timesheet", "work_date", "task"], condition=Q(task__isnull=False), name="uniq_entry_task_day"),
            models.UniqueConstraint(fields=["timesheet", "work_date", "activity"], condition=Q(activity__isnull=False),
                                    name="uniq_entry_activity_day"),
        ]
        indexes = [models.Index(fields=["task", "work_date"]), models.Index(fields=["work_date"])]
