"""LV-04: full-week approved absence => leave-only sheet generated idempotently at week close."""
import datetime

from django.db import transaction
from django.utils import timezone

from apps.approvals.models import ApprovalEvent
from apps.audit import services as audit
from apps.organisation.models import Employee
from apps.timesheets.models import Timesheet
from apps.workcal.calc import build_week

from .deadlines import Availability, deadlines


def generate_leave_only_sheets(week_start: datetime.date, now=None) -> int:
    now = now or timezone.now()
    created = 0
    last = None
    while True:
        qs = Employee.objects.filter(status=Employee.ACTIVE, joining_date__lte=week_start + datetime.timedelta(days=6)) \
            .select_related("organisation").order_by("id")
        if last:
            qs = qs.filter(id__gt=last)
        batch = list(qs[:500])
        if not batch:
            break
        for emp in batch:
            week_end = week_start + datetime.timedelta(days=7)
            if now < datetime.datetime.combine(week_end, datetime.time.min, tzinfo=now.tzinfo or datetime.UTC):
                continue                                      # only after the week has closed
            days = build_week(emp, week_start)
            sched = sum(d.scheduled for d in days)
            absent = sum(d.credited + d.unpaid for d in days)
            if sched == 0 or absent < sched:
                continue                                      # not a full-week absence
            if _create(emp, week_start, now):
                created += 1
        last = batch[-1].id
    return created


@transaction.atomic
def _create(emp, week_start, now) -> bool:
    sheet, was_created = Timesheet.objects.get_or_create(employee=emp, week_start=week_start, defaults={"source": "system"})
    if not was_created:
        return False                                          # idempotent (T06); never touches an employee-created sheet
    orig, eff = deadlines(emp, week_start, Availability(emp, week_start))
    sheet.exempt, sheet.original_deadline, sheet.effective_deadline = True, orig, eff
    sheet.policy_version = emp.organisation.policy_version
    if emp.organisation.auto_approve_leave_only:
        sheet.status = Timesheet.APPROVED
        sheet.revision += 1
        ApprovalEvent.objects.create(timesheet=sheet, employee=emp, actor=None, action="auto_approve", from_status="draft",
                                     to_status="approved", revision=sheet.revision, reason="Full-week approved absence")
    sheet.save()
    audit.record(None, "timesheet.leave_only_generated", "Timesheet", sheet.id, None,
                 {"week_start": week_start, "auto_approved": emp.organisation.auto_approve_leave_only})
    return True
