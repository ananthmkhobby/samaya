from apps.common.errors import NotFound
from apps.organisation.selectors import employees_for

from .models import Timesheet


def timesheets_for(scope):
    """Own sheet, plus direct reports' for managers, all for admins (read access only)."""
    return Timesheet.objects.filter(employee_id__in=employees_for(scope).values("id")).select_related("employee")


def get_timesheet(scope, pk) -> Timesheet:
    try:
        return timesheets_for(scope).get(pk=pk)
    except Exception:
        raise NotFound("Not found.")
