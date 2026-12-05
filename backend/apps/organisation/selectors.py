"""All Employee reads go through here and are scoped. Do not query Employee in views."""
from django.core.exceptions import ValidationError
from django.db.models import Prefetch, Q

from apps.common.errors import NotFound
from apps.common.scope import Scope

from .models import Employee, EmploymentHistory, ReportingAssignment


def _with_current(qs, today):
    return qs.prefetch_related(
        Prefetch("reporting_lines", queryset=ReportingAssignment.objects.filter(effective__contains=today)
                 .select_related("manager"), to_attr="current_reporting"),
        Prefetch("history", queryset=EmploymentHistory.objects.filter(effective__contains=today)
                 .select_related("org_unit"), to_attr="current_history"),
    )


def report_ids(scope: Scope):
    return ReportingAssignment.objects.filter(manager_id=scope.employee_id, effective__contains=scope.today
                                              ).values("employee_id")


def employees_for(scope: Scope):
    base = Employee.objects.filter(organisation_id=scope.organisation_id)
    if scope.is_admin:
        qs = base
    elif scope.is_manager:
        qs = base.filter(Q(id=scope.employee_id) | Q(id__in=report_ids(scope)))
    else:
        qs = base.filter(id=scope.employee_id)
    return _with_current(qs.order_by("number"), scope.today)


def get_employee(scope: Scope, pk) -> Employee:
    """Missing, malformed id and out-of-scope all yield the same 404 (no existence leak)."""
    try:
        return employees_for(scope).get(pk=pk)
    except (Employee.DoesNotExist, ValueError, ValidationError):
        raise NotFound("Not found.")


def is_direct_report(scope: Scope, employee_id) -> bool:
    return report_ids(scope).filter(employee_id=employee_id).exists()
