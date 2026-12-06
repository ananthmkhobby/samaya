import datetime

from django.db import transaction
from django.db.utils import IntegrityError

from apps.allocations.models import Allocation
from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden
from apps.organisation.models import Employee

from .models import Project, Task


@transaction.atomic
def create_project(scope, data) -> Project:
    if not (scope.is_admin or scope.is_manager or scope.has_role("project_manager")):
        raise Forbidden("Only administrators, managers and project managers can create projects.")
    # administrators may name any owner; everyone else becomes the owner of the project they create
    owner_id = data.get("owner_id") if scope.is_admin and data.get("owner_id") else scope.employee_id
    owner = Employee.objects.filter(pk=owner_id, organisation_id=scope.organisation_id, status=Employee.ACTIVE).first()
    if owner is None:
        raise DomainError("Owner not found.", {"owner_id": ["invalid"]})
    try:
        with transaction.atomic():
            p = Project.objects.create(organisation_id=scope.organisation_id, owner=owner, code=data["code"], name=data["name"],
                                       client=data.get("client", ""), start_date=data.get("start_date"), end_date=data.get("end_date"),
                                       billable=data.get("billable", True), budget_minutes=data.get("budget_minutes"))
    except IntegrityError:
        raise Conflict("Project code already exists or dates invalid.")
    audit.record(scope.user_id, "project.create", "Project", p.id, None, {"code": p.code, "name": p.name, "owner_id": str(owner.id)})
    return p


@transaction.atomic
def create_task(scope, project: Project, data) -> Task:
    if not (scope.is_admin or project.owner_id == scope.employee_id):
        raise Forbidden("Only the project owner or an administrator can create planned tasks.")
    if project.status != Project.ACTIVE:
        raise DomainError("Project is archived.")
    t = Task.objects.create(project=project, name=data["name"], owner_id=data.get("owner_id"), estimate_minutes=data.get("estimate_minutes"),
                            start_date=data.get("start_date"), end_date=data.get("end_date"), created_by_id=scope.employee_id)
    audit.record(scope.user_id, "task.create", "Task", t.id, None, {"project_id": str(project.id), "name": t.name})
    return t


@transaction.atomic
def create_adhoc_task(scope, project_id, name) -> Task:
    """Employee-created ad hoc task: requires a current allocation (or ownership) on an active project."""
    today = scope.today
    project = Project.objects.filter(pk=project_id, organisation_id=scope.organisation_id, status=Project.ACTIVE).first()
    allowed = project is not None and (
        project.owner_id == scope.employee_id
        or Allocation.objects.filter(employee_id=scope.employee_id, project=project, effective__contains=today).exists())
    if not allowed:
        raise DomainError("Project not found or not assigned to you.", {"project_id": ["invalid"]}, code="not_found")
    name = name.strip()
    existing = Task.objects.filter(project=project, adhoc=True, created_by_id=scope.employee_id, name__iexact=name,
                                   status=Task.ACTIVE).first()
    if existing:
        return existing                                    # reuse instead of creating duplicates
    t = Task.objects.create(project=project, name=name, adhoc=True, created_by_id=scope.employee_id,
                            start_date=None, end_date=None)
    audit.record(scope.user_id, "task.adhoc_create", "Task", t.id, None, {"project_id": str(project.id), "name": name})
    return t


def task_eligible_on(task: Task, allocs_for_project: list, day: datetime.date, employee_id) -> bool:
    if task.status != Task.ACTIVE or task.project.status != Project.ACTIVE:
        return False
    if task.start_date and day < task.start_date or task.end_date and day > task.end_date:
        return False
    p = task.project
    if p.start_date and day < p.start_date or p.end_date and day > p.end_date:
        return False
    if task.adhoc and task.created_by_id != employee_id:
        return False
    return any(day in a.effective for a in allocs_for_project) or p.owner_id == employee_id
