"""Business operations. Every function takes a server-built Scope; nothing trusts the client."""
import datetime

from django.db import transaction
from django.db.utils import IntegrityError
from psycopg.types.range import Range

from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden, NotFound
from apps.common.scope import Scope
from apps.identity.models import User

from . import selectors
from .models import Employee, EmploymentHistory, OrgUnit, ReportingAssignment

MANAGER_EDITABLE = {"name", "weekly_minutes", "contract_end_date"}
ADMIN_EDITABLE = MANAGER_EDITABLE | {"number", "employment_type"}


def _snapshot(e: Employee):
    return {"number": e.number, "email": e.email, "name": e.name, "employment_type": e.employment_type,
            "weekly_minutes": e.weekly_minutes, "status": e.status,
            "contract_end_date": e.contract_end_date, "joining_date": e.joining_date}


def _open(start):
    return Range(start, None, "[)")


def _is_descendant_or_same(unit: OrgUnit, root_id) -> bool:
    node, hops = unit, 0
    while node is not None and hops < 50:
        if node.pk == root_id:
            return True
        node, hops = node.parent, hops + 1
    return False


def _current_unit(employee_id, today):
    h = EmploymentHistory.objects.filter(employee_id=employee_id, effective__contains=today).select_related("org_unit").first()
    return h.org_unit if h else None


@transaction.atomic
def create_employee(scope: Scope, data: dict) -> Employee:
    if not (scope.is_admin or scope.is_manager):
        raise Forbidden("You cannot create employees.")
    if scope.is_admin and data.get("manager_id"):
        manager = selectors.get_employee(scope, data["manager_id"])
    else:
        manager = Employee.objects.get(pk=scope.employee_id)  # managers can only add their OWN direct reports
    if manager.status != Employee.ACTIVE:
        raise DomainError("Manager is inactive.")

    mgr_unit = _current_unit(manager.id, scope.today)
    if data.get("org_unit_id"):
        unit = OrgUnit.objects.filter(pk=data["org_unit_id"], organisation_id=scope.organisation_id, archived=False).first()
        if unit is None:
            raise NotFound("Org unit not found.")
        # a non-admin manager may only place reports in their own unit subtree
        if not scope.is_admin and not (mgr_unit and _is_descendant_or_same(unit, mgr_unit.pk)):
            raise Forbidden("You can only add people to your own department (or one under it). Choose 'My department'.")
    else:
        unit = mgr_unit
    if unit is None:
        raise DomainError("org_unit_id is required.", {"org_unit_id": ["required"]})

    if Employee.objects.filter(organisation_id=scope.organisation_id, number=data["number"]).exists():
        raise DomainError("Employee number already exists.", {"number": ["duplicate"]})
    email = data["email"].lower()
    if User.objects.filter(email__iexact=email).exists() or Employee.objects.filter(
            organisation_id=scope.organisation_id, email__iexact=email).exists():
        raise DomainError("Email already in use.", {"email": ["duplicate"]})

    try:
        with transaction.atomic():
            user = User.objects.create_user(email=email)  # unusable password; invite/reset token flow lands in M3
            emp = Employee.objects.create(
                organisation_id=scope.organisation_id, user=user, number=data["number"], email=email,
                name=data["name"], joining_date=data["joining_date"], employment_type=data["employment_type"],
                weekly_minutes=data.get("weekly_minutes", 2400), contract_end_date=data.get("contract_end_date"))
            EmploymentHistory.objects.create(employee=emp, org_unit=unit, designation=data["designation"],
                                             effective=_open(emp.joining_date))
            ReportingAssignment.objects.create(employee=emp, manager=manager, effective=_open(emp.joining_date))
    except IntegrityError:
        raise Conflict("Employee conflicts with existing data.")
    audit.record(scope.user_id, "employee.create", "Employee", emp.id, None,
                 {**_snapshot(emp), "manager_id": str(manager.id), "org_unit_id": str(unit.id)})
    return emp


@transaction.atomic
def update_employee(scope: Scope, employee: Employee, data: dict) -> Employee:
    """`employee` must come from selectors.get_employee (already in scope)."""
    if scope.is_admin:
        allowed = ADMIN_EDITABLE
    elif scope.is_manager and employee.id != scope.employee_id and selectors.is_direct_report(scope, employee.id):
        allowed = MANAGER_EDITABLE
    else:
        raise Forbidden("You cannot edit this employee.")  # includes self-edit of protected profile fields
    illegal = set(data) - allowed
    if illegal:
        raise Forbidden("Protected fields: " + ", ".join(sorted(illegal)))
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    before = _snapshot(employee)
    if "number" in data and Employee.objects.filter(organisation_id=employee.organisation_id, number=data["number"]
                                                    ).exclude(pk=employee.pk).exists():
        raise DomainError("Employee number already exists.", {"number": ["duplicate"]})
    for k, v in data.items():
        setattr(employee, k, v)
    try:
        employee.full_clean(exclude=["user"])
        employee.save()
    except Exception as e:
        if hasattr(e, "message_dict"):
            raise DomainError("Validation failed.", e.message_dict)
        raise
    audit.record(scope.user_id, "employee.update", "Employee", employee.id, before, _snapshot(employee))
    return employee


@transaction.atomic
def deactivate_employee(scope: Scope, employee: Employee) -> Employee:
    if not (scope.is_admin or (scope.is_manager and selectors.is_direct_report(scope, employee.id))):
        raise Forbidden("You cannot deactivate this employee.")
    if employee.id == scope.employee_id:
        raise Forbidden("You cannot deactivate yourself.")
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    before = _snapshot(employee)
    employee.status = Employee.INACTIVE
    employee.save(update_fields=["status"])
    if employee.user_id:
        User.objects.filter(pk=employee.user_id).update(is_active=False)  # Django's auth backend rejects inactive users, so existing sessions die on next request
    audit.record(scope.user_id, "employee.deactivate", "Employee", employee.id, before, _snapshot(employee))
    return employee


@transaction.atomic
def reactivate_employee(scope: Scope, employee: Employee) -> Employee:
    """Administrator-only undo of a deactivation. The person must be sent a new password link afterwards."""
    if not scope.is_admin:
        raise Forbidden("Only administrators can reactivate employees.")
    employee = Employee.objects.select_for_update().get(pk=employee.pk)
    if employee.status == Employee.ACTIVE:
        raise DomainError("Employee is already active.")
    before = _snapshot(employee)
    employee.status = Employee.ACTIVE
    employee.save(update_fields=["status"])
    if employee.user_id:
        User.objects.filter(pk=employee.user_id).update(is_active=True)
    audit.record(scope.user_id, "employee.reactivate", "Employee", employee.id, before, _snapshot(employee))
    return employee


@transaction.atomic
def transfer_manager(scope: Scope, employee: Employee, new_manager_id, effective: datetime.date) -> ReportingAssignment:
    """Admin-only handoff. Closes the current line at `effective`, opens a new one; history is preserved."""
    if not scope.is_admin:
        raise Forbidden("Only administrators can transfer reporting lines.")
    new_manager = selectors.get_employee(scope, new_manager_id)
    if new_manager.id == employee.id:
        raise DomainError("An employee cannot report to themselves.")
    # cycle check: walk up from the new manager at `effective`
    node, hops = new_manager.id, 0
    while node is not None and hops < 100:
        if node == employee.id:
            raise DomainError("Reporting hierarchy cannot contain a cycle.")
        line = ReportingAssignment.objects.filter(employee_id=node, effective__contains=effective).first()
        node, hops = (line.manager_id if line else None), hops + 1
    cur = ReportingAssignment.objects.select_for_update().filter(employee=employee, effective__contains=effective).first()
    if cur is not None:
        if cur.effective.lower >= effective:
            raise DomainError("Effective date must be after the current assignment starts.")
        cur.effective = Range(cur.effective.lower, effective, "[)")
        cur.save(update_fields=["effective"])
    line = ReportingAssignment.objects.create(employee=employee, manager=new_manager, effective=_open(effective))
    audit.record(scope.user_id, "employee.transfer", "Employee", employee.id, None,
                 {"manager_id": str(new_manager.id), "effective": effective.isoformat()})
    return line


DEFAULT_ACTIVITIES = [  # REQUIREMENTS §4: default non-project activities; time off never counts as productive
    ("HOLIDAY", "Company holiday", False, True), ("LEAVE", "Leave", False, True), ("SICK", "Sick leave", False, True),
    ("TRAINING", "Training", True, False), ("ADMIN", "Administration", True, False), ("MEETINGS", "Meetings", True, False),
    ("BENCH", "Bench", False, False), ("BIZDEV", "Business development", True, False)]


def ensure_default_activities(org) -> int:
    from apps.projects.models import ActivityType
    n = 0
    for code, name, productive, time_off in DEFAULT_ACTIVITIES:
        _, created = ActivityType.objects.get_or_create(organisation=org, code=code, defaults={"name": name, "productive": productive, "time_off": time_off})
        n += int(created)
    return n
