from apps.organisation.selectors import employees_for

from .models import Allocation


def allocations_for(scope):
    ids = employees_for(scope).values("id")
    return Allocation.objects.filter(employee_id__in=ids).select_related("project").order_by("employee__number", "effective")
