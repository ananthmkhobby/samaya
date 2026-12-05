import datetime
import uuid

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from apps.common.errors import DomainError


class Organisation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=20, unique=True)
    timezone = models.CharField(max_length=64, default="Asia/Kolkata")
    # --- timesheet policy (single published version for now; versioning is a later step) ---
    deadline_weekday = models.PositiveSmallIntegerField(default=4)            # Mon=0 .. Fri=4
    deadline_time = models.TimeField(default=datetime.time(18, 0))
    grace_working_days = models.PositiveSmallIntegerField(default=1)          # after leave/holiday; return day counts as day one
    shortage_policy = models.CharField(max_length=10, default="warn", choices=[("warn", "warn"), ("block", "block")])
    auto_approve_leave_only = models.BooleanField(default=False)              # off until policy approved (§22)
    quiet_start = models.TimeField(default=datetime.time(21, 0))
    quiet_end = models.TimeField(default=datetime.time(7, 0))
    correction_working_days = models.PositiveSmallIntegerField(default=2)
    overtime_policy = models.CharField(max_length=10, default="warn", choices=[("warn", "warn"), ("block", "block")])
    time_increment_minutes = models.PositiveSmallIntegerField(default=1)
    daily_limit_minutes = models.PositiveSmallIntegerField(default=720)       # chat/grid warn->block above this per day
    policy_version = models.PositiveIntegerField(default=1)

    def __str__(self):
        return self.code


class OrgUnit(models.Model):
    """Department / business unit / team (nested)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(Organisation, on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("name"), "organisation", "parent", name="uniq_orgunit_name_per_parent",
                                    nulls_distinct=False),
            models.CheckConstraint(condition=~Q(parent=F("id")), name="orgunit_not_own_parent"),
        ]

    def clean_hierarchy(self):
        """Reject cycles by walking ancestors (bounded)."""
        node, hops = self.parent, 0
        while node is not None:
            if node.pk == self.pk:
                raise DomainError("Org unit hierarchy cannot contain a cycle.", {"parent": ["cycle"]})
            node, hops = node.parent, hops + 1
            if hops > 50:
                raise DomainError("Org unit hierarchy too deep.")

    def save(self, *a, **kw):
        self.clean_hierarchy()
        super().save(*a, **kw)

    def __str__(self):
        return self.name


class Employee(models.Model):
    ACTIVE, INACTIVE = "active", "inactive"
    TYPES = [(x, x) for x in ("full_time", "part_time", "contractor", "intern")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)  # immutable internal ID
    organisation = models.ForeignKey(Organisation, on_delete=models.PROTECT)
    user = models.OneToOneField("identity.User", null=True, blank=True, on_delete=models.PROTECT)
    number = models.CharField(max_length=40)
    email = models.EmailField()
    name = models.CharField(max_length=200)
    joining_date = models.DateField()
    contract_end_date = models.DateField(null=True, blank=True)
    employment_type = models.CharField(max_length=20, choices=TYPES)
    weekly_minutes = models.PositiveIntegerField(default=2400, validators=[MaxValueValidator(10080)])
    status = models.CharField(max_length=10, default=ACTIVE, choices=[(ACTIVE, ACTIVE), (INACTIVE, INACTIVE)])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organisation", "number"], name="uniq_employee_number_per_org"),
            models.UniqueConstraint(Lower("email"), "organisation", name="uniq_employee_email_per_org"),
            models.CheckConstraint(condition=Q(weekly_minutes__lte=10080), name="employee_weekly_minutes_max"),
            models.CheckConstraint(
                condition=Q(contract_end_date__isnull=True) | Q(contract_end_date__gte=F("joining_date")),
                name="employee_contract_after_joining"),
        ]

    def __str__(self):
        return self.number




class EmploymentHistory(models.Model):
    """Effective-dated unit + designation. Past rows are never edited, only closed."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="history")
    org_unit = models.ForeignKey(OrgUnit, on_delete=models.PROTECT)
    designation = models.CharField(max_length=150)
    effective = DateRangeField()  # [start, end) ; end NULL = open

    class Meta:
        constraints = [ExclusionConstraint(name="no_overlap_employment_history",
                                           expressions=[("employee", RangeOperators.EQUAL), ("effective", RangeOperators.OVERLAPS)])]
        indexes = [models.Index(fields=["employee"])]


class ReportingAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="reporting_lines")
    manager = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="reports_lines")
    effective = DateRangeField()

    class Meta:
        constraints = [
            ExclusionConstraint(name="no_overlap_reporting_assignment",
                                expressions=[("employee", RangeOperators.EQUAL), ("effective", RangeOperators.OVERLAPS)]),
            models.CheckConstraint(condition=~Q(employee=F("manager")), name="no_self_report"),
        ]
        indexes = [models.Index(fields=["manager"])]
