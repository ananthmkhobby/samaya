"""Deterministic booking maths and preview building. The LLM never does arithmetic or picks dates."""
import datetime
import hashlib
import json
from collections import defaultdict

from django.db.models import Q
from django.utils import timezone

from apps.allocations.models import Allocation
from apps.projects.models import Project, Task
from apps.timesheets.models import Timesheet
from apps.timesheets.services import _range, validate_entries
from apps.workcal.calc import build_week, summarize, week_days


class Unrepresentable(Exception):
    pass


def even_distribution(total: int, days: list, increment: int = 1) -> dict:
    """Split `total` minutes across `days`; remainder goes to the earliest dates, in `increment` units."""
    if not days:
        raise Unrepresentable("no eligible days")
    if total % increment:
        raise Unrepresentable(f"{total} minutes cannot be represented in {increment}-minute increments")
    units, n = total // increment, len(days)
    base, rem = divmod(units, n)
    return {d: (base + (1 if i < rem else 0)) * increment for i, d in enumerate(days)}


def canonical_hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def current_week_start(org_today: datetime.date) -> datetime.date:
    return org_today - datetime.timedelta(days=org_today.weekday())


def eligible_tasks(emp, week_start):
    week = week_days(week_start)
    proj_ids = set(Allocation.objects.filter(employee=emp, effective__overlap=_range(week[0], week[-1])).values_list("project_id", flat=True))
    proj_ids |= set(Project.objects.filter(owner=emp).values_list("id", flat=True))
    return (Task.objects.filter(project_id__in=proj_ids, status=Task.ACTIVE, project__status=Project.ACTIVE)
            .filter(Q(adhoc=False) | Q(created_by=emp)).select_related("project").order_by("project__code", "name"))


def resolve_task(emp, week_start, ref: str):
    """Returns ('ok', task) | ('ambiguous', [tasks]) | ('none', None). Never guesses between several matches."""
    ref = ref.strip()
    qs = list(eligible_tasks(emp, week_start))
    for t in qs:
        if str(t.id) == ref:
            return "ok", t
    exact = [t for t in qs if t.name.lower() == ref.lower() or f"{t.project.code} {t.name}".lower() == ref.lower()]
    if len(exact) == 1:
        return "ok", exact[0]
    cand = exact or [t for t in qs if ref.lower() in t.name.lower()]
    if len(cand) == 1:
        return "ok", cand[0]
    return ("ambiguous", cand) if cand else ("none", None)


def existing_entries(sheet):
    if sheet is None:
        return []
    return [{"work_date": e.work_date, "task_id": e.task_id, "activity_id": e.activity_id, "minutes": e.minutes, "remarks": e.remarks}
            for e in sheet.entries.all()]


def _totals(emp, week_start, entries):
    booked, timeoff = defaultdict(int), defaultdict(int)
    from apps.projects.models import ActivityType
    off = set(ActivityType.objects.filter(organisation_id=emp.organisation_id, time_off=True).values_list("id", flat=True))
    for e in entries:
        booked[e["work_date"]] += e["minutes"]
        if e.get("activity_id") in off:
            timeoff[e["work_date"]] += e["minutes"]
    return summarize(build_week(emp, week_start), booked, timeoff)


def build_preview(emp, org, sheet, week_start, new_entries, *, kind, summary_text, extra_warnings=(), extra_blocking=()):
    """Common preview assembly: validates with the same rules as the grid, computes before/after totals and policy flags."""
    errors, per_day = validate_entries(emp, week_start, new_entries)
    blocking = list(extra_blocking) + [f"{k}: {v}" for k, v in errors.items()]
    warnings = list(extra_warnings)
    if sheet is not None and sheet.status not in Timesheet.EDITABLE:
        blocking.append(f"The timesheet is {sheet.status} and cannot be edited by chat; use recall/return/reopen.")
    from apps.approvals.services import period_locked
    if (sheet is None or sheet.status != Timesheet.REOPENED) and period_locked(emp.organisation_id, week_start):
        blocking.append("This period is closed.")
    for d, m in sorted(per_day.items()):
        if m > org.daily_limit_minutes:
            blocking.append(f"{d}: {m} minutes exceeds the daily limit of {org.daily_limit_minutes} minutes")
    before = _totals(emp, week_start, existing_entries(sheet))
    after = _totals(emp, week_start, new_entries)
    if after["overtime_minutes"] > 0:
        msg = f"{after['overtime_minutes']} minutes over the {after['expected_minutes']}-minute target"
        (blocking if org.overtime_policy == "block" else warnings).append(
            ("Overtime blocked by policy: " if org.overtime_policy == "block" else "Overtime: ") + msg)
    if after["shortage_minutes"] > 0:
        warnings.append(f"Shortage: {after['shortage_minutes']} minutes below target")
    return {
        "kind": kind, "summary": summary_text, "week_start": week_start.isoformat(),
        "entries": [{"work_date": e["work_date"].isoformat() if hasattr(e["work_date"], "isoformat") else e["work_date"],
                     "task_id": str(e["task_id"]) if e.get("task_id") else None,
                     "activity_id": str(e["activity_id"]) if e.get("activity_id") else None, "minutes": e["minutes"]}
                    for e in sorted(new_entries, key=lambda x: (x["work_date"], str(x.get("task_id") or x.get("activity_id"))))],
        "before": before, "after": after, "warnings": warnings, "blocking_errors": blocking,
        "required_reason": bool(after["overtime_minutes"] or after["shortage_minutes"]),
    }


def make_expiry(now=None):
    from django.conf import settings
    return (now or timezone.now()) + datetime.timedelta(seconds=settings.PROPOSAL_TTL_SECONDS)
