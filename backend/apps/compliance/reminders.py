"""Scheduled reminder scan (§7). Idempotent: dedupe keys make re-runs and retries harmless (T15)."""
import datetime

from django.utils import timezone

from apps.notifications.services import notify
from apps.organisation.models import Employee, ReportingAssignment
from apps.timesheets.models import Timesheet

from .deadlines import Availability, correction_deadline, deadlines, in_quiet_hours, org_tz

BATCH = 500
OPEN_STATES = (Timesheet.DRAFT, Timesheet.RETURNED, Timesheet.REOPENED)


def _monday(d):
    return d - datetime.timedelta(days=d.weekday())


def scan(now=None, weeks_back=3) -> dict:
    now = now or timezone.now()
    stats = {"pre": 0, "overdue": 0, "escalated": 0, "suppressed": 0}
    last_id = None
    while True:                                           # keyset pagination: bounded memory at any org size
        qs = Employee.objects.filter(status=Employee.ACTIVE).select_related("organisation").order_by("id")
        if last_id:
            qs = qs.filter(id__gt=last_id)
        batch = list(qs[:BATCH])
        if not batch:
            break
        for emp in batch:
            _scan_employee(emp, now, weeks_back, stats)
        last_id = batch[-1].id
    return stats


def _scan_employee(emp, now, weeks_back, stats):
    org = emp.organisation
    if in_quiet_hours(org, now):
        stats["suppressed"] += 1
        return
    today = now.astimezone(org_tz(org)).date()
    cur = _monday(today)
    sheets = {s.week_start: s for s in Timesheet.objects.filter(employee=emp, week_start__gte=cur - datetime.timedelta(weeks=weeks_back))}
    av = Availability(emp, cur - datetime.timedelta(weeks=weeks_back))
    if av.on_leave(today):                                # no reminders during approved leave/holiday
        stats["suppressed"] += 1
        return
    mgr_line = ReportingAssignment.objects.filter(employee=emp, effective__contains=today).select_related("manager").first()
    for i in range(weeks_back + 1):
        ws = cur - datetime.timedelta(weeks=i)
        if ws + datetime.timedelta(days=6) < emp.joining_date:
            continue
        sheet = sheets.get(ws)
        if sheet and (sheet.exempt or sheet.status not in OPEN_STATES):
            continue
        _orig, eff = deadlines(emp, ws, av)
        if sheet and sheet.status == Timesheet.RETURNED and sheet.correction_due:
            eff = sheet.correction_due                    # returned sheets have their own correction deadline
        link = f"/me/timesheet?week={ws.isoformat()}"
        if eff - datetime.timedelta(hours=24) <= now < eff:
            if notify(emp, "reminder_pre", f"pre:{emp.id}:{ws}", "Timesheet due soon",
                      f"Your timesheet for the week of {ws} is due soon.", link):
                stats["pre"] += 1
        elif now >= eff:
            if notify(emp, "reminder_overdue", f"overdue:{emp.id}:{ws}", "Timesheet overdue",
                      f"Your timesheet for the week of {ws} is overdue.", link):
                stats["overdue"] += 1
            if now >= eff + datetime.timedelta(hours=48) and mgr_line:
                if notify(mgr_line.manager, "reminder_escalation", f"escalate:{emp.id}:{ws}", "Team timesheet overdue",
                          f"{emp.name}'s timesheet for the week of {ws} is overdue.", f"/manager/team/{emp.id}"):
                    stats["escalated"] += 1


def remind_manually(scope, employee_ids, week_start, today) -> dict:
    """Manager-triggered reminder, scoped to direct reports; at most one per employee/week/day."""
    from apps.common.errors import Forbidden
    from apps.organisation import selectors
    if not (scope.is_admin or scope.is_manager):
        raise Forbidden("You cannot send reminders.")
    sent, skipped = [], []
    for eid in employee_ids:
        emp = selectors.get_employee(scope, eid)          # 404 for out-of-scope ids
        if emp.id == scope.employee_id or not (scope.is_admin or selectors.is_direct_report(scope, emp.id)):
            raise Forbidden("You can only remind your direct reports.")
        ok = notify(emp, "reminder_manual", f"manual:{emp.id}:{week_start}:{today}", "Timesheet reminder",
                    f"Please complete your timesheet for the week of {week_start}.", f"/me/timesheet?week={week_start}")
        (sent if ok else skipped).append(str(emp.id))
    return {"sent": sent, "skipped_duplicate": skipped}


__all__ = ["scan", "remind_manually", "correction_deadline"]
