import datetime
from decimal import Decimal

from django.db import transaction
from django.db.utils import IntegrityError
from psycopg.types.range import Range

from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden, NotFound
from apps.organisation import selectors as org_sel
from apps.projects.models import Project

from .models import Allocation
from .planning import peak_load, percent_equivalent


def _scope_check(scope, employee_id):
    if scope.is_admin:
        return
    if scope.is_manager and org_sel.is_direct_report(scope, employee_id):
        return
    raise Forbidden("You cannot manage allocations for this employee.")


@transaction.atomic
def create_allocation(scope, data) -> Allocation:
    employee = org_sel.get_employee(scope, data["employee_id"])        # 404 if out of scope
    _scope_check(scope, employee.id)
    project = Project.objects.filter(pk=data["project_id"], organisation_id=scope.organisation_id).first()
    if project is None or project.status != Project.ACTIVE:
        raise NotFound("Project not found or archived.")
    start, end_incl = data["start"], data.get("end")
    if end_incl and end_incl < start:
        raise DomainError("end must not be before start.", {"end": ["invalid"]})
    end_excl = end_incl + datetime.timedelta(days=1) if end_incl else None
    if (project.start_date and start < project.start_date) or (project.end_date and end_incl and end_incl > project.end_date):
        raise DomainError("Allocation must fall within the project dates.", {"start": ["outside_project"]})
    percent, minutes = data.get("percent"), data.get("weekly_minutes")
    if (percent is None) == (minutes is None):
        raise DomainError("Provide exactly one of percent or weekly_minutes.")
    from apps.organisation.models import Employee
    Employee.objects.select_for_update().get(pk=employee.pk)             # serialise concurrent allocation changes per employee
    candidate = Allocation(employee=employee, project=project, effective=Range(start, end_excl, "[)"),
                           percent=Decimal(percent) if percent is not None else None, weekly_minutes=minutes,
                           approver_id=scope.employee_id)
    others = list(Allocation.objects.filter(employee=employee, effective__overlap=candidate.effective))
    peak = peak_load(others + [candidate], employee, start, end_excl)
    reason = (data.get("override_reason") or "").strip()
    if peak > 100 and not reason:
        raise DomainError(f"Allocation would load the employee to {peak:.0f}% of capacity; an override reason is required.",
                          {"override_reason": ["capacity_exceeded"]}, code="capacity_exceeded")
    candidate.override_reason = reason if peak > 100 else ""
    try:
        with transaction.atomic():
            candidate.save()
    except IntegrityError:
        raise Conflict("An allocation for this employee and project already overlaps these dates.")
    audit.record(scope.user_id, "allocation.create", "Allocation", candidate.id, None,
                 {"employee_id": str(employee.id), "project_id": str(project.id), "start": start, "end": end_incl,
                  "percent": percent, "weekly_minutes": minutes, "override_reason": candidate.override_reason,
                  "peak_percent": f"{peak:.2f}"})
    return candidate


@transaction.atomic
def end_allocation(scope, allocation_id, end_incl: datetime.date) -> Allocation:
    from .selectors import allocations_for
    alloc = allocations_for(scope).select_for_update(of=("self",)).filter(pk=allocation_id).first()
    if alloc is None:
        raise NotFound("Not found.")
    _scope_check(scope, alloc.employee_id)
    if end_incl < scope.today:
        raise DomainError("Past allocation history cannot be changed.", {"end": ["in_past"]})
    if end_incl < alloc.effective.lower:
        raise DomainError("end must not be before start.", {"end": ["invalid"]})
    before = {"end_exclusive": alloc.effective.upper}
    alloc.effective = Range(alloc.effective.lower, end_incl + datetime.timedelta(days=1), "[)")
    alloc.save(update_fields=["effective"])
    audit.record(scope.user_id, "allocation.end", "Allocation", alloc.id, before, {"end_exclusive": alloc.effective.upper})
    return alloc


__all__ = ["create_allocation", "end_allocation", "percent_equivalent"]
