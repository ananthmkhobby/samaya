"""Server-built authorisation scope (DESIGN §4). Never derived from request payloads."""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from django.utils import timezone

ROLE_ADMIN, ROLE_MANAGER, ROLE_PM, ROLE_FINANCE = "admin", "manager", "project_manager", "finance"


@dataclass(frozen=True)
class Scope:
    user_id: object
    employee_id: object | None
    organisation_id: object | None
    roles: frozenset = field(default_factory=frozenset)
    today: datetime.date = field(default_factory=lambda: timezone.localdate())

    @property
    def is_admin(self):
        return ROLE_ADMIN in self.roles

    @property
    def is_finance(self):
        return ROLE_FINANCE in self.roles

    @property
    def is_manager(self):
        return ROLE_MANAGER in self.roles

    def has_role(self, role):
        return role in self.roles


def build_scope(user) -> Scope:
    """One query-set of grants + one employee lookup per request (cache on request)."""
    from apps.identity.models import RoleGrant
    from apps.organisation.models import Employee

    today = timezone.localdate()
    if not user or not user.is_authenticated or not user.is_active:
        return Scope(None, None, None, frozenset(), today)
    emp = Employee.objects.filter(user_id=user.id, status=Employee.ACTIVE).only("id", "organisation_id").first()
    roles = set(
        RoleGrant.objects.active_on(today).filter(user_id=user.id).values_list("role", flat=True)
    )
    if emp is None:
        return Scope(user.id, None, None, frozenset(), today)  # no active employee => no data access
    return Scope(user.id, emp.id, emp.organisation_id, frozenset(roles), today)


def scope_for(request) -> Scope:
    if not hasattr(request, "_samaya_scope"):
        request._samaya_scope = build_scope(request.user)
    return request._samaya_scope
