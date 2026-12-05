from rest_framework.permissions import BasePermission

from .scope import scope_for


class HasEmployeeScope(BasePermission):
    """Authenticated AND mapped to an active employee. Everything domain-related requires this."""
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and scope_for(request).employee_id)
