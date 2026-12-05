"""Row counts + integrity facts, stored next to each backup and compared after a restore (T18)."""
import json

from django.core.management.base import BaseCommand
from django.db import connection

from apps.audit.services import verify_chain

TABLES = ["identity_user", "organisation_employee", "organisation_reportingassignment", "projects_project", "projects_task",
          "allocations_allocation", "timesheets_timesheet", "timesheets_timeentry", "approvals_approvalevent",
          "approvals_timesheetrevision", "audit_auditevent", "notifications_notification"]


def manifest():
    out = {}
    with connection.cursor() as c:
        for t in TABLES:
            c.execute(f"SELECT count(*) FROM {t}")  # noqa: S608  # nosec B608
            out[t] = c.fetchone()[0]
        c.execute("SELECT count(*) FROM timesheets_timesheet s WHERE s.status IN ('approved','locked') AND NOT EXISTS "
                  "(SELECT 1 FROM approvals_timesheetrevision r WHERE r.timesheet_id = s.id AND r.kind = 'approved')"
                  " AND s.source = 'employee'")
        out["approved_sheets_without_snapshot"] = c.fetchone()[0]
    out["audit_chain_first_broken_id"] = verify_chain()
    return out


class Command(BaseCommand):
    def handle(self, *a, **kw):
        self.stdout.write(json.dumps(manifest(), sort_keys=True))
