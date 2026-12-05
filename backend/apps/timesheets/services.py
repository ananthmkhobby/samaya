import datetime
from collections import defaultdict

from django.db import transaction
from django.db.utils import IntegrityError

from apps.allocations.models import Allocation
from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden, NotFound
from apps.projects.models import ActivityType, Task
from apps.projects.services import task_eligible_on
from apps.workcal.calc import build_week, summarize, week_days

from .models import Timesheet, TimeEntry

MAX_ENTRIES = 200   # bound payload size per grid save


def validate_week_start(week_start: datetime.date):
    if week_start.weekday() != 0:
        raise DomainError("week_start must be a Monday.", {"week_start": ["not_monday"]})


def get_or_create_own_sheet(scope, week_start) -> Timesheet:
    validate_week_start(week_start)
    from apps.organisation.models import Employee
    emp = Employee.objects.get(pk=scope.employee_id)
    if week_start + datetime.timedelta(days=6) < emp.joining_date:
        raise DomainError("Week is before your joining date.", {"week_start": ["before_joining"]})
    sheet, created = Timesheet.objects.get_or_create(employee_id=scope.employee_id, week_start=week_start)
    if created:
        audit.record(scope.user_id, "timesheet.create", "Timesheet", sheet.id, None, {"week_start": week_start})
    return sheet


def sheet_view(sheet: Timesheet) -> dict:
    entries = list(sheet.entries.select_related("task__project", "activity").order_by("work_date"))
    booked, timeoff = defaultdict(int), defaultdict(int)
    for e in entries:
        booked[e.work_date] += e.minutes
        if e.activity_id and e.activity.time_off:
            timeoff[e.work_date] += e.minutes
    days = build_week(sheet.employee, sheet.week_start)
    summary = summarize(days, booked, timeoff)
    productive = sum(e.minutes for e in entries if e.task_id or (e.activity_id and e.activity.productive))
    summary["productive_minutes"] = productive
    return {
        "id": str(sheet.id), "employee_id": str(sheet.employee_id), "week_start": sheet.week_start.isoformat(),
        "status": sheet.status, "revision": sheet.revision, "editable": sheet.status in Timesheet.EDITABLE,
        "days": [{"date": d.date.isoformat(), "scheduled_minutes": d.scheduled, "credited_minutes": d.credited,
                  "unpaid_minutes": d.unpaid, "booked_minutes": booked.get(d.date, 0)} for d in days],
        "entries": [{"id": str(e.id), "work_date": e.work_date.isoformat(), "minutes": e.minutes, "remarks": e.remarks,
                     "task": ({"id": str(e.task_id), "name": e.task.name, "project_code": e.task.project.code} if e.task_id else None),
                     "activity": ({"id": str(e.activity_id), "code": e.activity.code} if e.activity_id else None)} for e in entries],
        "summary": summary,
    }


def validate_entries(emp, week_start, entries: list[dict]):
    """Shared by the grid save and chat previews: one rule set, one place. Returns ({index|day: message}, minutes_per_day)."""
    week = week_days(week_start)
    week_set = set(week)
    task_ids = {e["task_id"] for e in entries if e.get("task_id")}
    act_ids = {e["activity_id"] for e in entries if e.get("activity_id")}
    tasks = {t.id: t for t in Task.objects.filter(pk__in=task_ids).select_related("project")
             if t.project.organisation_id == emp.organisation_id}
    acts = {a.id: a for a in ActivityType.objects.filter(pk__in=act_ids, organisation_id=emp.organisation_id)}
    allocs = defaultdict(list)
    for a in Allocation.objects.filter(employee=emp, project_id__in={t.project_id for t in tasks.values()},
                                       effective__overlap=_range(week[0], week[-1])):
        allocs[a.project_id].append(a)

    errors, seen, per_day = {}, set(), defaultdict(int)
    for i, e in enumerate(entries):
        d, m = e["work_date"], e["minutes"]
        t, a = e.get("task_id"), e.get("activity_id")
        key = (d, t, a)
        if (t is None) == (a is None):
            errors[i] = "exactly one of task_id/activity_id required"
        elif d not in week_set:
            errors[i] = "work_date outside the timesheet week"
        elif d < emp.joining_date or (emp.contract_end_date and d > emp.contract_end_date):
            errors[i] = "outside employment dates"
        elif key in seen:
            errors[i] = "duplicate task/activity for this date"
        elif t and (t not in tasks or not task_eligible_on(tasks[t], allocs[tasks[t].project_id], d, emp.id)):
            errors[i] = "task not eligible on this date"
        elif a and a not in acts:
            errors[i] = "unknown activity"
        seen.add(key)
        per_day[d] += m
    for d, total in per_day.items():
        if total > 1440:
            errors[f"day:{d}"] = "more than 24 hours in a day"
    return errors, per_day


@transaction.atomic
def replace_entries(scope, sheet_id, expected_revision: int, entries: list[dict]) -> Timesheet:
    """Atomic replace of the draft grid. Only the owner may edit; stale revision -> 409; only editable states."""
    if len(entries) > MAX_ENTRIES:
        raise DomainError(f"At most {MAX_ENTRIES} entries per save.")
    sheet = Timesheet.objects.select_for_update().select_related("employee").filter(pk=sheet_id).first()
    if sheet is None or sheet.employee_id != scope.employee_id:
        # not found and not-mine are indistinguishable; sheets visible read-only to managers are still not editable by them
        from .selectors import timesheets_for
        if sheet is not None and timesheets_for(scope).filter(pk=sheet_id).exists():
            raise Forbidden("Only the owner can edit a timesheet.")
        raise NotFound("Not found.")
    if sheet.revision != expected_revision:
        raise Conflict("The timesheet changed since you loaded it; reload and reapply.", code="stale_revision")
    if sheet.status not in Timesheet.EDITABLE:
        raise Conflict(f"Timesheet is {sheet.status} and cannot be edited.", code="not_editable")
    from apps.approvals.services import period_locked
    if sheet.status != Timesheet.REOPENED and period_locked(sheet.employee.organisation_id, sheet.week_start):
        raise Conflict("This period is closed.", code="period_locked")

    emp = sheet.employee
    errors, per_day = validate_entries(emp, sheet.week_start, entries)
    if errors:
        raise DomainError("Timesheet entries are invalid.", {"entries": [f"{k}: {v}" for k, v in errors.items()]}, code="validation_error")

    before = sheet.entries.count()
    sheet.entries.all().delete()
    try:
        TimeEntry.objects.bulk_create([TimeEntry(timesheet=sheet, work_date=e["work_date"], task_id=e.get("task_id"),
                                                 activity_id=e.get("activity_id"), minutes=e["minutes"],
                                                 remarks=e.get("remarks", "")) for e in entries])
    except IntegrityError:
        raise DomainError("Duplicate entries.")
    sheet.revision += 1
    sheet.save(update_fields=["revision", "updated_at"])
    audit.record(scope.user_id, "timesheet.entries_replace", "Timesheet", sheet.id, {"entries": before, "revision": sheet.revision - 1},
                 {"entries": len(entries), "revision": sheet.revision, "total_minutes": sum(per_day.values())})
    return sheet


def _range(first, last):
    from psycopg.types.range import Range
    return Range(first, last + datetime.timedelta(days=1), "[)")
