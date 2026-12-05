from django.db import transaction
from django.db.utils import IntegrityError

from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden
from apps.organisation import selectors as org_sel

from .models import Holiday, LeaveRecord


@transaction.atomic
def add_holiday(scope, date, name, location="") -> Holiday:
    if not scope.is_admin:
        raise Forbidden("Only administrators manage holidays.")
    try:
        with transaction.atomic():
            h = Holiday.objects.create(organisation_id=scope.organisation_id, date=date, name=name, location=location)
    except IntegrityError:
        raise Conflict("Holiday already exists for that date.")
    audit.record(scope.user_id, "holiday.create", "Holiday", h.id, None, {"date": date, "name": name})
    return h


@transaction.atomic
def record_leave(scope, employee_id, date, minutes, leave_type, paid=True, source_id="") -> LeaveRecord:
    """Approved leave is recorded by an authorised manager/admin (or imported). Employees cannot self-approve."""
    emp = org_sel.get_employee(scope, employee_id)
    if emp.id == scope.employee_id or not (scope.is_admin or (scope.is_manager and org_sel.is_direct_report(scope, emp.id))):
        raise Forbidden("You cannot record leave for this employee.")
    if not 0 < minutes <= 1440:
        raise DomainError("minutes must be between 1 and 1440.", {"minutes": ["invalid"]})
    try:
        with transaction.atomic():
            r = LeaveRecord.objects.create(employee=emp, date=date, minutes=minutes, leave_type=leave_type, paid=paid,
                                           source_id=source_id, created_by_id=scope.employee_id)
    except IntegrityError:
        raise Conflict("Approved leave already exists for that date.")
    audit.record(scope.user_id, "leave.record", "LeaveRecord", r.id, None,
                 {"employee_id": str(emp.id), "date": date, "minutes": minutes, "type": leave_type, "paid": paid})
    return r
