import uuid

from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower


class Project(models.Model):
    ACTIVE, ARCHIVED = "active", "archived"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey("organisation.Organisation", on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    client = models.CharField(max_length=200, blank=True)
    owner = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="owned_projects")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, default=ACTIVE, choices=[(ACTIVE, ACTIVE), (ARCHIVED, ARCHIVED)])
    billable = models.BooleanField(default=True)
    budget_minutes = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("code"), "organisation", name="uniq_project_code_per_org"),
            models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(start_date__isnull=True) | Q(end_date__gte=F("start_date")),
                                   name="project_dates_valid"),
        ]


class Task(models.Model):
    ACTIVE, CLOSED = "active", "closed"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="tasks")
    name = models.CharField(max_length=200)
    owner = models.ForeignKey("organisation.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    estimate_minutes = models.PositiveIntegerField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, default=ACTIVE, choices=[(ACTIVE, ACTIVE), (CLOSED, CLOSED)])
    adhoc = models.BooleanField(default=False)
    created_by = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")
    external_id = models.CharField(max_length=100, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(end_date__isnull=True) | Q(start_date__isnull=True) | Q(end_date__gte=F("start_date")),
                                              name="task_dates_valid")]
        indexes = [models.Index(fields=["project", "status"])]


class ActivityType(models.Model):
    """Default non-project activities (leave, holiday, training, ...). `productive`=False reduces productive capacity."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey("organisation.Organisation", on_delete=models.PROTECT)
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=100)
    productive = models.BooleanField(default=True)
    time_off = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["organisation", "code"], name="uniq_activity_code_per_org")]
