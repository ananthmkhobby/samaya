"""Scoped reporting (REQUIREMENTS §8). All aggregation happens in SQL; every query starts from `report_employee_ids(scope)`.
Defaults: only APPROVED hours. Draft/submitted/approved are never silently mixed. Finance is forced to approved."""
import datetime

from django.db.models import Count, OuterRef, Q, Subquery, Sum

from apps.common.errors import DomainError, NotFound
from apps.common.scope import Scope
from apps.organisation.models import Employee, EmploymentHistory
from apps.organisation.selectors import employees_for
from apps.timesheets.models import Timesheet, TimeEntry

MAX_RANGE_DAYS = 400
MAX_ROWS = 20000

BASIS = {
    "draft": [Timesheet.DRAFT, Timesheet.RETURNED, Timesheet.REOPENED],
    "submitted": [Timesheet.SUBMITTED],
    "approved": [Timesheet.APPROVED, Timesheet.LOCKED],
}
GROUPS = {
    "employee": ("timesheet__employee__number", "timesheet__employee__name"),
    "project": ("task__project__code", "task__project__name"),
    "task": ("task_id", "task__name", "task__project__code"),
    "activity": ("activity__code",),
    "week": ("timesheet__week_start",),
    "status": ("timesheet__status",),
    "department": ("dept",),
    "billable": ("task__project__billable",),
    "adhoc": ("task__adhoc",),
}


def report_employee_ids(scope: Scope):
    """Who may appear in a report. Finance/admin: organisation; manager: self + direct reports; employee: self."""
    if scope.is_admin or scope.is_finance:
        return Employee.objects.filter(organisation_id=scope.organisation_id).values("id")
    return employees_for(scope).values("id")


def parse_range(params):
    try:
        start = datetime.date.fromisoformat(params["from"])
        end = datetime.date.fromisoformat(params["to"])
    except (KeyError, ValueError, TypeError):
        raise DomainError("from and to (YYYY-MM-DD) are required.", {"from": ["invalid"]})
    if end < start or (end - start).days > MAX_RANGE_DAYS:
        raise DomainError(f"Range must be 0-{MAX_RANGE_DAYS} days.", {"to": ["invalid"]})
    return start, end


def resolve_basis(scope: Scope, requested):
    if scope.is_finance and not (scope.is_admin or scope.is_manager):
        return ["approved"]                                   # finance sees approved data only
    req = requested or ["approved"]
    if isinstance(req, str):
        req = [x for x in req.split(",") if x]
    bad = [b for b in req if b not in BASIS]
    if bad:
        raise DomainError("basis must be any of draft, submitted, approved.", {"basis": ["invalid"]})
    return req


def effort(scope: Scope, params: dict) -> dict:
    start, end = parse_range(params)
    basis = resolve_basis(scope, params.get("basis"))
    group_by = params.get("group_by") or ["employee", "project"]
    if isinstance(group_by, str):
        group_by = [g for g in group_by.split(",") if g]
    if any(g not in GROUPS for g in group_by):
        raise DomainError("Unknown group_by.", {"group_by": ["invalid"]})
    if isinstance(group_by, str):
        group_by = [g for g in group_by.split(",") if g]
    if not group_by or any(g not in GROUPS for g in group_by):
        raise DomainError("Invalid group_by.", {"group_by": [f"allowed: {', '.join(GROUPS)}"]})
    statuses = [s for b in basis for s in BASIS[b]]
    qs = TimeEntry.objects.filter(timesheet__employee_id__in=report_employee_ids(scope), work_date__range=(start, end),
                                  timesheet__status__in=statuses)
    if params.get("employee_id"):
        if not report_employee_ids(scope).filter(id=params["employee_id"]).exists():
            raise NotFound("Not found.")                      # out-of-scope id: same as missing (T02)
        qs = qs.filter(timesheet__employee_id=params["employee_id"])
    if params.get("project_id"):
        qs = qs.filter(task__project_id=params["project_id"])
    if params.get("task_id"):
        qs = qs.filter(task_id=params["task_id"])
    if params.get("employment_type"):
        qs = qs.filter(timesheet__employee__employment_type=params["employment_type"])
    dept = Subquery(EmploymentHistory.objects.filter(employee_id=OuterRef("timesheet__employee_id"), effective__contains=OuterRef("work_date"))
                    .values("org_unit__name")[:1])                       # effective-dated: department AS OF the work date
    qs = qs.annotate(dept=dept)
    fields = [f for g in group_by for f in GROUPS[g]]
    rows = list(qs.values(*fields).annotate(minutes=Sum("minutes"), entries=Count("id"), distinct_tasks=Count("task_id", distinct=True))
                .order_by(*fields)[: MAX_ROWS + 1])
    truncated = len(rows) > MAX_ROWS
    rows = rows[:MAX_ROWS]
    total = qs.aggregate(m=Sum("minutes"), t=Count("task_id", distinct=True))   # distinct by task ID, never by name
    return {"report": "effort", "from": start.isoformat(), "to": end.isoformat(), "basis": basis, "group_by": group_by,
            "rows": rows, "truncated": truncated, "total_minutes": total["m"] or 0, "distinct_task_count": total["t"] or 0,
            "no_data": not rows}


def _ratio(num, den):
    return None if not den else round(num / den, 4)          # zero denominator => N/A (null)


def utilisation(scope: Scope, params: dict) -> dict:
    """productive = booked productive / available productive capacity; billable = billable booked / the same capacity."""
    from apps.workcal.calc import build_week
    start, end = parse_range(params)
    if (end - start).days > 91:
        raise DomainError("Utilisation range is limited to 13 weeks.", {"to": ["too_long"]})
    basis = resolve_basis(scope, params.get("basis"))
    statuses = [s for b in basis for s in BASIS[b]]
    emps = list(Employee.objects.filter(id__in=report_employee_ids(scope), status=Employee.ACTIVE).order_by("number")[:500])
    monday0 = start - datetime.timedelta(days=start.weekday())
    weeks = [monday0 + datetime.timedelta(weeks=i) for i in range(((end - monday0).days // 7) + 1)]
    out = []
    for e in emps:
        cap = sum(d.available for w in weeks for d in build_week(e, w) if start <= d.date <= end)
        agg = TimeEntry.objects.filter(timesheet__employee=e, work_date__range=(start, end), timesheet__status__in=statuses) \
            .aggregate(productive=Sum("minutes", filter=Q(task__isnull=False) | Q(activity__productive=True)),
                       billable=Sum("minutes", filter=Q(task__project__billable=True)))
        prod, bill = agg["productive"] or 0, agg["billable"] or 0
        out.append({"employee": e.number, "name": e.name, "capacity_minutes": cap, "productive_minutes": prod, "billable_minutes": bill,
                    "productive_utilisation": _ratio(prod, cap), "billable_utilisation": _ratio(bill, cap)})
    tc, tp, tb = (sum(r[k] for r in out) for k in ("capacity_minutes", "productive_minutes", "billable_minutes"))
    return {"report": "utilisation", "basis": basis, "rows": out, "productive_utilisation": _ratio(tp, tc), "billable_utilisation": _ratio(tb, tc),
            "no_data": not out}


def compliance(scope: Scope, params: dict) -> dict:
    """submission compliance = eligible submitted-or-approved / eligible employees (exempt excluded). One week."""
    from apps.compliance.deadlines import Availability, deadlines
    try:
        ws = datetime.date.fromisoformat(params["week_start"])
    except (KeyError, ValueError, TypeError):
        raise DomainError("week_start is required.", {"week_start": ["invalid"]})
    if ws.weekday() != 0:
        raise DomainError("week_start must be a Monday.", {"week_start": ["not_monday"]})
    now = params["now"] if isinstance(params.get("now"), datetime.datetime) else datetime.datetime.now(datetime.UTC)  # never client-supplied
    emps = list(Employee.objects.filter(id__in=report_employee_ids(scope), status=Employee.ACTIVE,
                                        joining_date__lte=ws + datetime.timedelta(days=6)).select_related("organisation").order_by("number")[:500])
    sheets = {s.employee_id: s for s in Timesheet.objects.filter(employee_id__in=[e.id for e in emps], week_start=ws)}
    rows, eligible, done = [], 0, 0
    counts = {"not_started": 0, "draft": 0, "overdue": 0, "extended": 0, "exempt": 0, "awaiting_approval": 0, "approved": 0, "late": 0}
    for e in emps:
        s = sheets.get(e.id)
        if s and s.exempt:
            counts["exempt"] += 1
            rows.append({"employee": e.number, "employee_id": str(e.id), "name": e.name, "state": "exempt"})
            continue
        orig, eff = (s.original_deadline, s.effective_deadline) if s and s.effective_deadline else deadlines(e, ws, Availability(e, ws))
        status = s.status if s else "not_started"
        eligible += 1
        if status in ("submitted", "approved", "locked"):
            done += 1
        state = {"submitted": "awaiting_approval", "approved": "approved", "locked": "approved"}.get(status)
        if state is None:
            state = "overdue" if now > eff else ("not_started" if status == "not_started" else "draft")
        if eff > orig and state not in ("approved", "awaiting_approval") and now <= eff:
            state = "extended"                                  # not overdue until the adjusted deadline
        counts[state] = counts.get(state, 0) + 1
        late = bool(s and s.late)
        counts["late"] += 1 if late else 0
        rows.append({"employee": e.number, "employee_id": str(e.id), "name": e.name, "state": state, "late": late, "deadline": eff.isoformat()})
    return {"report": "compliance", "week_start": ws.isoformat(), "eligible": eligible, "completed": done,
            "compliance": _ratio(done, eligible), "counts": counts, "rows": rows, "no_data": not emps}


def allocations(scope: Scope, params: dict) -> dict:
    """Planned (effective-dated allocation, schedule-aware) vs actual (booked) minutes per employee/project for one week."""
    from apps.allocations.models import Allocation
    from apps.allocations.planning import planned_minutes
    from apps.timesheets.services import _range
    try:
        ws = datetime.date.fromisoformat(params["week_start"])
    except (KeyError, ValueError, TypeError):
        raise DomainError("week_start is required.", {"week_start": ["invalid"]})
    if ws.weekday() != 0:
        raise DomainError("week_start must be a Monday.", {"week_start": ["not_monday"]})
    basis = resolve_basis(scope, params.get("basis"))
    statuses = [s for b in basis for s in BASIS[b]]
    allocs = Allocation.objects.filter(employee_id__in=report_employee_ids(scope),
                                       effective__overlap=_range(ws, ws + datetime.timedelta(days=6))).select_related("employee", "project")[:2000]
    actual = {(r["timesheet__employee_id"], r["task__project_id"]): r["m"] for r in
              TimeEntry.objects.filter(timesheet__employee_id__in=report_employee_ids(scope), timesheet__week_start=ws,
                                       timesheet__status__in=statuses, task__isnull=False)
              .values("timesheet__employee_id", "task__project_id").annotate(m=Sum("minutes"))}
    rows = [{"employee": a.employee.number, "project": a.project.code, "planned_minutes": planned_minutes(a, a.employee, ws),
             "actual_minutes": actual.get((a.employee_id, a.project_id), 0)} for a in allocs]
    return {"report": "allocations", "week_start": ws.isoformat(), "basis": basis, "rows": rows, "no_data": not rows}


REPORTS = {"effort": effort, "utilisation": utilisation, "compliance": compliance, "allocations": allocations}


def can_run(scope: Scope, report: str) -> bool:
    if scope.is_admin or scope.is_manager:
        return True
    if scope.is_finance:
        return report in ("effort", "utilisation", "allocations")     # approved data only; no compliance (employee-level conduct)
    return report == "effort"                                          # employees: their own effort only (scope = self)


# ------------------------------------------------------------------ project effort (project owner view) -------------
PROJECT_BASES = {"approved": BASIS["approved"], "submitted": BASIS["submitted"] + BASIS["approved"]}


def projects_in_scope(scope: Scope):
    """Projects whose effort the caller may review: ones they OWN; admin and finance: every project in the organisation."""
    from apps.projects.models import Project
    qs = Project.objects.filter(organisation_id=scope.organisation_id)
    if not (scope.is_admin or scope.is_finance):
        qs = qs.filter(owner_id=scope.employee_id)
    return qs


def my_projects(scope: Scope) -> list:
    return [{"id": str(p.id), "code": p.code, "name": p.name, "status": p.status, "budget_minutes": p.budget_minutes}
            for p in projects_in_scope(scope).order_by("code")[:500]]


def project_effort(scope: Scope, params: dict) -> dict:
    """Hours booked against ONE project: totals, by person, by task, by week, and budget burn. The owner sees only the hours on
    their own project (names of people who booked to it), never the rest of those people's timesheets. Drafts are never shown."""
    start, end = parse_range(params)
    basis = params.get("basis") or "approved"
    if basis not in PROJECT_BASES:
        raise DomainError("basis must be approved or submitted.", {"basis": ["invalid"]})
    project = projects_in_scope(scope).filter(id=params.get("project_id") or None).first() if _is_uuid(params.get("project_id")) else None
    if project is None:
        raise NotFound("Not found.")                          # not yours and non-existent look the same
    statuses = PROJECT_BASES[basis]
    base = TimeEntry.objects.filter(task__project=project, timesheet__status__in=statuses)
    inrange = base.filter(work_date__range=(start, end))
    by_person = list(inrange.values("timesheet__employee__number", "timesheet__employee__name").annotate(minutes=Sum("minutes"))
                     .order_by("-minutes", "timesheet__employee__name")[:500])
    by_task = list(inrange.values("task_id", "task__name", "task__estimate_minutes", "task__adhoc").annotate(minutes=Sum("minutes"))
                   .order_by("-minutes")[:500])
    by_week = list(inrange.values("timesheet__week_start").annotate(minutes=Sum("minutes")).order_by("timesheet__week_start")[:60])
    total = inrange.aggregate(m=Sum("minutes"), people=Count("timesheet__employee_id", distinct=True))
    to_date = base.aggregate(m=Sum("minutes"))["m"] or 0
    pending = TimeEntry.objects.filter(task__project=project, timesheet__status__in=BASIS["submitted"], work_date__range=(start, end)
                                       ).aggregate(m=Sum("minutes"))["m"] or 0
    budget = project.budget_minutes
    return {"report": "project_effort", "project": {"id": str(project.id), "code": project.code, "name": project.name,
                                                    "status": project.status, "budget_minutes": budget},
            "from": start.isoformat(), "to": end.isoformat(), "basis": basis,
            "total_minutes": total["m"] or 0, "people": total["people"] or 0, "booked_to_date_minutes": to_date,
            "budget_used": None if not budget else round(to_date / budget, 4), "awaiting_approval_minutes": pending,
            "by_person": by_person, "by_task": by_task, "by_week": by_week, "no_data": not by_person}


def _is_uuid(v):
    import uuid
    try:
        uuid.UUID(str(v))
        return True
    except (ValueError, TypeError):
        return False
