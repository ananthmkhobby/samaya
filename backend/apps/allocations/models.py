import uuid

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateRangeField, RangeOperators
from django.db import models
from django.db.models import Q


class Allocation(models.Model):
    """Effective-dated. Past rows are never edited: ending sets the upper bound; changes create a new row."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="allocations")
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="allocations")
    effective = DateRangeField()
    percent = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    weekly_minutes = models.PositiveIntegerField(null=True, blank=True)
    override_reason = models.CharField(max_length=300, blank=True)
    approver = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(Q(percent__isnull=False, weekly_minutes__isnull=True) | Q(percent__isnull=True, weekly_minutes__isnull=False)),
                name="allocation_percent_xor_minutes"),
            models.CheckConstraint(condition=Q(percent__isnull=True) | (Q(percent__gt=0) & Q(percent__lte=100)),
                                   name="allocation_percent_range"),
            ExclusionConstraint(name="no_overlap_allocation_per_project",
                                expressions=[("employee", RangeOperators.EQUAL), ("project", RangeOperators.EQUAL),
                                             ("effective", RangeOperators.OVERLAPS)]),
        ]
        indexes = [models.Index(fields=["employee"]), models.Index(fields=["project"])]
