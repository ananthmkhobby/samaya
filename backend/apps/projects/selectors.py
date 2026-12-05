from django.db.models import Q

from apps.allocations.models import Allocation
from apps.common.errors import NotFound
from apps.organisation.selectors import employees_for

from .models import Project


def projects_for(scope):
    base = Project.objects.filter(organisation_id=scope.organisation_id)
    if scope.is_admin:
        return base.order_by("code")
    visible_emps = employees_for(scope).values("id")
    allocated = Allocation.objects.filter(employee_id__in=visible_emps).values("project_id")
    return base.filter(Q(owner_id=scope.employee_id) | Q(id__in=allocated)).distinct().order_by("code")


def get_project(scope, pk) -> Project:
    try:
        return projects_for(scope).get(pk=pk)
    except Exception:  # missing / malformed / not visible -> identical 404
        raise NotFound("Not found.")
