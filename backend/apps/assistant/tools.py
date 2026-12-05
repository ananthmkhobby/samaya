"""Allowlisted typed tools (REQUIREMENTS §9.4). Identity/scope come from `Ctx`, never from model-supplied arguments.
Tools only READ or create *proposals*. There is deliberately no confirm/approve/commit tool."""
import datetime
from dataclasses import dataclass
from typing import Literal

from django.core.exceptions import ValidationError as DjValidationError
from django.db import transaction
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from apps.allocations.models import Allocation
from apps.approvals.services import TRANSITIONS
from apps.organisation.models import Employee
from apps.projects.models import Project
from apps.projects.services import task_eligible_on
from apps.timesheets.models import Timesheet
from apps.timesheets.services import _range, sheet_view
from apps.workcal.calc import build_week, week_days

from apps.reports import services as rep

from . import booking
from .models import ActionProposal


class ToolRejected(Exception):
    """Model asked for a tool that does not exist / is not allowed for this role."""


@dataclass(frozen=True)
class Ctx:
    scope: object
    employee: Employee
    conversation: object | None
    today: datetime.date


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WeekArgs(Strict):
    week_start: datetime.date | None = None
    week_offset: int = Field(default=0, ge=-12, le=12)


class NoArgs(Strict):
    pass


class SearchArgs(WeekArgs):
    query: str = Field(default="", max_length=100)


class BookItem(Strict):
    task: str = Field(min_length=1, max_length=120)
    minutes: int = Field(ge=1, le=60000)
    daily: dict[datetime.date, int] | None = None


class BookArgs(WeekArgs):
    operation: Literal["add", "replace"] | None = None
    distribution: Literal["even"] = "even"
    items: list[BookItem] = Field(min_length=1, max_length=20)


class EntryOp(Strict):
    work_date: datetime.date
    task: str = Field(min_length=1, max_length=120)
    action: Literal["set", "delete"]
    minutes: int | None = Field(default=None, ge=0, le=1440)


class ChangeArgs(WeekArgs):
    ops: list[EntryOp] = Field(min_length=1, max_length=50)


class AdhocArgs(Strict):
    project: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=2, max_length=200)


class UndoArgs(Strict):
    action_id: str | None = Field(default=None, max_length=40)


def _week(ctx, a: WeekArgs):
    if a.week_start:
        if a.week_start.weekday() != 0:
            raise ValueError("week_start must be a Monday")
        return a.week_start, "requested"
    base = booking.current_week_start(ctx.today)
    return base + datetime.timedelta(weeks=a.week_offset), ("default: current week" if a.week_offset == 0 else "requested offset")


def _sheet(ctx, ws):
    return Timesheet.objects.filter(employee=ctx.employee, week_start=ws).first()


def _propose(ctx, kind, payload, preview, sheet, blocking=None):
    blocking = bool(preview.get("blocking_errors")) if blocking is None else blocking
    payload = {**payload, "kind": kind}
    p = ActionProposal.objects.create(
        actor=ctx.employee, conversation=ctx.conversation, kind=kind, payload=payload, payload_hash=booking.canonical_hash(payload),
        sheet_id=sheet.id if sheet else None, expected_revision=sheet.revision if sheet else 0,
        policy_version=ctx.employee.organisation.policy_version, blocking=blocking, required_reason=preview.get("required_reason", False),
        state=ActionProposal.PROPOSED if blocking else ActionProposal.AWAITING, expires_at=booking.make_expiry(),
        preview={}, )
    p.preview = {**preview, "proposal_id": str(p.id), "expires_at": p.expires_at.isoformat(), "expected_revision": p.expected_revision,
                 "confirmable": not blocking}
    p.save(update_fields=["preview"])
    return {"type": "proposal", **p.preview}


# ---------------- read tools ----------------
def get_my_projects(ctx, a: NoArgs):
    ws = booking.current_week_start(ctx.today)
    ids = set(Allocation.objects.filter(employee=ctx.employee, effective__overlap=_range(ws, ws + datetime.timedelta(days=6)))
              .values_list("project_id", flat=True))
    ps = Project.objects.filter(id__in=ids, status=Project.ACTIVE).order_by("code")[:50]
    return {"type": "data", "projects": [{"code": p.code, "name": p.name} for p in ps]}


def search_tasks(ctx, a: SearchArgs):
    ws, _ = _week(ctx, a)
    q = a.query.lower()
    ts = [t for t in booking.eligible_tasks(ctx.employee, ws) if q in t.name.lower() or q in t.project.code.lower()][:30]
    return {"type": "data", "tasks": [{"id": str(t.id), "name": t.name, "project": t.project.code} for t in ts]}


def get_timesheet(ctx, a: WeekArgs):
    ws, src = _week(ctx, a)
    sheet = _sheet(ctx, ws)
    if sheet is None:
        days = build_week(ctx.employee, ws)
        return {"type": "data", "week_start": ws.isoformat(), "week_source": src, "exists": False,
                "expected_minutes": sum(d.expected for d in days), "booked_minutes": 0}
    v = sheet_view(sheet)
    return {"type": "data", "week_start": ws.isoformat(), "week_source": src, "exists": True, "status": v["status"],
            "revision": v["revision"], "summary": v["summary"], "entries": v["entries"][:60]}


# ---------------- preview (write-proposing) tools ----------------
def preview_time_booking(ctx, a: BookArgs):
    emp, org = ctx.employee, ctx.employee.organisation
    ws, src = _week(ctx, a)
    sheet = _sheet(ctx, ws)
    existing = booking.existing_entries(sheet)
    resolved, problems = [], []
    for it in a.items:
        status, t = booking.resolve_task(emp, ws, it.task)
        if status == "ok":
            resolved.append((it, t))
        elif status == "ambiguous":
            problems.append({"task": it.task, "candidates": [{"id": str(c.id), "name": c.name, "project": c.project.code} for c in t[:8]]})
        else:
            problems.append({"task": it.task, "candidates": []})
    if problems:
        return {"type": "clarification", "reason": "task_unresolved", "week_start": ws.isoformat(), "problems": problems}
    task_ids = {t.id for _, t in resolved}
    if a.operation is None and any(e["task_id"] in task_ids for e in existing):
        return {"type": "clarification", "reason": "add_or_replace", "week_start": ws.isoformat(),
                "message": "Those tasks already have hours this week. Should I add to them or replace them?"}
    op = a.operation or "add"
    days_info = [d for d in build_week(emp, ws) if d.available > 0]
    allocs = list(Allocation.objects.filter(employee=emp, effective__overlap=_range(*[week_days(ws)[0], week_days(ws)[-1]])))
    new, blocking = [], []
    for it, t in resolved:
        palloc = [x for x in allocs if x.project_id == t.project_id]
        elig = [d.date for d in days_info if task_eligible_on(t, palloc, d.date, emp.id)]
        try:
            if it.daily:
                dist = dict(it.daily)
                if sum(dist.values()) != it.minutes:
                    raise booking.Unrepresentable(f"daily minutes for '{t.name}' do not add up to the requested {it.minutes}")
                bad = [str(d) for d in dist if d not in elig]
                if bad:
                    raise booking.Unrepresentable(f"'{t.name}' cannot be booked on {', '.join(bad)} (not an eligible working day)")
            else:
                dist = booking.even_distribution(it.minutes, elig, org.time_increment_minutes)
        except booking.Unrepresentable as e:
            blocking.append(str(e))
            continue
        new += [{"work_date": d, "task_id": t.id, "activity_id": None, "minutes": m, "remarks": ""} for d, m in dist.items() if m > 0]
    if op == "replace":
        merged = [e for e in existing if e["task_id"] not in task_ids] + new
    else:
        acc = {(e["work_date"], e["task_id"], e["activity_id"]): dict(e) for e in existing}
        for n in new:
            k = (n["work_date"], n["task_id"], n["activity_id"])
            if k in acc:
                acc[k]["minutes"] += n["minutes"]
            else:
                acc[k] = n
        merged = list(acc.values())
    desc = ", ".join(f"{it.minutes / 60:g}h {t.name}" for it, t in resolved)
    prev = booking.build_preview(emp, org, sheet, ws, merged, kind="time_booking", extra_blocking=blocking,
                                 summary_text=f"{'Add' if op == 'add' else 'Replace with'} {desc} for the week of {ws} "
                                              f"({'even distribution over eligible days' if not any(i.daily for i, _ in resolved) else 'your daily split'})")
    prev.update(operation=op, week_source=src, distribution=a.distribution)
    return _propose(ctx, "time_booking", {"week_start": ws.isoformat(), "entries": prev["entries"], "operation": op}, prev, sheet)


def preview_entry_change(ctx, a: ChangeArgs):
    emp, org = ctx.employee, ctx.employee.organisation
    ws, src = _week(ctx, a)
    sheet = _sheet(ctx, ws)
    if sheet is None:
        return {"type": "error", "message": "There is no timesheet for that week yet, so there is nothing to change."}
    cur = {(e["work_date"], e["task_id"], e["activity_id"]): dict(e) for e in booking.existing_entries(sheet)}
    for op in a.ops:
        status, t = booking.resolve_task(emp, ws, op.task)
        if status != "ok":
            return {"type": "clarification", "reason": "task_unresolved", "week_start": ws.isoformat(),
                    "problems": [{"task": op.task, "candidates": [{"id": str(c.id), "name": c.name} for c in (t or [])[:8]]}]}
        k = (op.work_date, t.id, None)
        if op.action == "delete":
            cur.pop(k, None)
        elif op.minutes is None:
            return {"type": "error", "message": "minutes is required when setting an entry."}
        else:
            cur[k] = {"work_date": op.work_date, "task_id": t.id, "activity_id": None, "minutes": op.minutes, "remarks": ""}
    prev = booking.build_preview(emp, org, sheet, ws, list(cur.values()), kind="entry_change",
                                 summary_text=f"Change {len(a.ops)} entr{'y' if len(a.ops) == 1 else 'ies'} in the week of {ws}")
    prev.update(week_source=src)
    return _propose(ctx, "entry_change", {"week_start": ws.isoformat(), "entries": prev["entries"]}, prev, sheet)


def preview_adhoc_task(ctx, a: AdhocArgs):
    ws = booking.current_week_start(ctx.today)
    ids = Allocation.objects.filter(employee=ctx.employee, effective__overlap=_range(ws, ws + datetime.timedelta(days=6))).values("project_id")
    cands = [p for p in Project.objects.filter(id__in=ids, status=Project.ACTIVE)
             if a.project.lower() in (p.code.lower(), p.name.lower())]
    if len(cands) != 1:
        return {"type": "clarification", "reason": "project_unresolved",
                "candidates": [{"code": p.code, "name": p.name} for p in Project.objects.filter(id__in=ids)[:10]]}
    prev = {"kind": "adhoc_task", "summary": f"Create ad hoc task '{a.name}' on project {cands[0].code}", "warnings": [],
            "blocking_errors": [], "required_reason": False}
    return _propose(ctx, "adhoc_task", {"project_id": str(cands[0].id), "name": a.name.strip()}, prev, None)


def _wk_sheet_for_workflow(ctx, a):
    ws, src = _week(ctx, a)
    return ws, src, _sheet(ctx, ws)


def preview_submission(ctx, a: WeekArgs):
    ws, src, sheet = _wk_sheet_for_workflow(ctx, a)
    org = ctx.employee.organisation
    if sheet is None:
        return {"type": "error", "message": "There is no timesheet for that week to submit."}
    v = sheet_view(sheet)
    s = v["summary"]
    blocking, warnings = [], []
    if sheet.status not in TRANSITIONS["submit"][0]:
        blocking.append(f"The timesheet is {sheet.status} and cannot be submitted.")
    if not v["entries"] and s["credited_minutes"] == 0:
        blocking.append("There is nothing to submit.")
    if org.shortage_policy == "block" and s["shortage_minutes"] > 0:
        blocking.append(f"Shortage of {s['shortage_minutes']} minutes blocks submission under policy.")
    if s["shortage_minutes"]:
        warnings.append(f"Shortage: {s['shortage_minutes']} minutes below target")
    if s["overtime_minutes"]:
        warnings.append(f"Overtime: {s['overtime_minutes']} minutes over target")
    prev = {"kind": "submission", "summary": f"Submit the timesheet for the week of {ws} for approval", "week_start": ws.isoformat(),
            "week_source": src, "after": s, "before": s, "warnings": warnings, "blocking_errors": blocking,
            "required_reason": bool(s["shortage_minutes"] or s["overtime_minutes"])}
    return _propose(ctx, "submission", {"week_start": ws.isoformat()}, prev, sheet)


def preview_recall(ctx, a: WeekArgs):
    ws, src, sheet = _wk_sheet_for_workflow(ctx, a)
    if sheet is None:
        return {"type": "error", "message": "There is no timesheet for that week."}
    blocking = [] if sheet.status == Timesheet.SUBMITTED else [f"Only a submitted timesheet can be recalled; this one is {sheet.status}."]
    prev = {"kind": "recall", "summary": f"Recall the submitted timesheet for the week of {ws}", "week_start": ws.isoformat(),
            "warnings": [], "blocking_errors": blocking, "required_reason": False}
    return _propose(ctx, "recall", {"week_start": ws.isoformat()}, prev, sheet)


def preview_undo(ctx, a: UndoArgs):
    """CHAT-03: undo is a compensating transaction restoring the pre-change entries, never deletion of history."""
    qs = ActionProposal.objects.filter(actor=ctx.employee, state=ActionProposal.SUCCEEDED, kind__in=["time_booking", "entry_change", "undo"])
    if a.action_id:
        try:
            qs = qs.filter(pk=a.action_id)
            list(qs[:1])  # force evaluation so a malformed id is caught here
        except (DjValidationError, ValueError):
            return {"type": "error", "message": "Unknown action."}
    target = qs.order_by("-created_at").first()
    if target is None or not target.result:
        return {"type": "error", "message": "There is nothing to undo."}
    ws = datetime.date.fromisoformat(target.payload["week_start"])
    sheet = _sheet(ctx, ws)
    before = target.result.get("before_entries", [])
    blocking = []
    if sheet is None or sheet.revision != target.result.get("revision"):
        blocking.append("The timesheet has changed since that action, so it can no longer be undone automatically.")
    entries = [{"work_date": datetime.date.fromisoformat(e["work_date"]), "task_id": e["task_id"], "activity_id": e["activity_id"],
                "minutes": e["minutes"], "remarks": ""} for e in before]
    import uuid as _uuid
    for e in entries:
        e["task_id"] = _uuid.UUID(e["task_id"]) if e["task_id"] else None
        e["activity_id"] = _uuid.UUID(e["activity_id"]) if e["activity_id"] else None
    prev = booking.build_preview(ctx.employee, ctx.employee.organisation, sheet, ws, entries, kind="undo",
                                 summary_text=f"Undo the earlier change to the week of {ws}", extra_blocking=blocking)
    return _propose(ctx, "undo", {"week_start": ws.isoformat(), "entries": prev["entries"], "undoes": str(target.id)}, prev, sheet)


# ---------------- manager / admin READ tools (REQUIREMENTS §9.1, M5). Scope = Scope.report_employee_ids; no writes. ----------------
class TeamArgs(WeekArgs):
    status: Literal["draft", "submitted", "approved", "returned", "not_started"] | None = None


class EffortArgs(Strict):
    employee: str = Field(min_length=1, max_length=120)
    task: str | None = Field(default=None, max_length=120)
    from_date: datetime.date | None = None
    to_date: datetime.date | None = None


NOT_FOUND_MSG = "I couldn't find a matching employee in the people you manage."      # identical for missing and out-of-scope


def _team_scope_check(ctx):
    if not (ctx.scope.is_manager or ctx.scope.is_admin):
        raise ToolRejected("manager tool")


def get_team_compliance(ctx, a: WeekArgs):
    ws, src = _week(ctx, a)
    r = rep.compliance(ctx.scope, {"week_start": ws.isoformat()})
    pending = [{"name": x["name"], "state": x["state"]} for x in r["rows"] if x["state"] in ("not_started", "draft", "overdue")][:50]
    return {"type": "data", "week_start": ws.isoformat(), "week_source": src, "eligible": r["eligible"], "completed": r["completed"],
            "compliance": r["compliance"], "counts": r["counts"], "pending": pending, "no_data": r["no_data"]}


def get_team_timesheets(ctx, a: TeamArgs):
    ws, src = _week(ctx, a)
    emps = list(Employee.objects.filter(id__in=rep.report_employee_ids(ctx.scope), status=Employee.ACTIVE).order_by("number")[:200])
    sheets = {s.employee_id: s for s in Timesheet.objects.filter(employee_id__in=[e.id for e in emps], week_start=ws)}
    rows = []
    for e in emps:
        st = sheets[e.id].status if e.id in sheets else "not_started"
        if a.status and (st != a.status):
            continue
        rows.append({"name": e.name, "status": st})
    return {"type": "data", "week_start": ws.isoformat(), "week_source": src, "timesheets": rows, "no_data": not rows}


def get_employee_task_effort(ctx, a: EffortArgs):
    q = a.employee.strip().lower()
    cands = [e for e in Employee.objects.filter(id__in=rep.report_employee_ids(ctx.scope)).order_by("number")[:500]
             if q in (e.number.lower(), e.name.lower()) or (len(q) >= 3 and q in e.name.lower())]
    if len(cands) != 1:
        return {"type": "data", "message": NOT_FOUND_MSG if not cands else "More than one person matches; please use the employee number."}
    emp = cands[0]
    ws = booking.current_week_start(ctx.today)
    start, end = a.from_date or ws, a.to_date or (ws + datetime.timedelta(days=6))
    params = {"from": start.isoformat(), "to": end.isoformat(), "employee_id": str(emp.id), "group_by": "task"}
    r = rep.effort(ctx.scope, params)
    rows = [x for x in r["rows"] if not a.task or a.task.lower() in (x.get("task__name") or "").lower()]
    return {"type": "data", "employee": emp.name, "from": r["from"], "to": r["to"], "basis": r["basis"],
            "tasks": [{"task": x["task__name"], "minutes": x["minutes"]} for x in rows if x["task__name"]], "no_data": not rows}


def get_team_allocation(ctx, a: WeekArgs):
    ws, src = _week(ctx, a)
    r = rep.allocations(ctx.scope, {"week_start": ws.isoformat()})
    return {"type": "data", "week_start": ws.isoformat(), "week_source": src, "allocations": r["rows"][:60], "no_data": r["no_data"]}


MANAGER_TOOLS = {
    "get_team_compliance": (WeekArgs, get_team_compliance, "Submission compliance for your team for a week."),
    "get_team_timesheets": (TeamArgs, get_team_timesheets, "Timesheet status of the people you manage."),
    "get_employee_task_effort": (EffortArgs, get_employee_task_effort, "Hours one of your reports booked per task."),
    "get_team_allocation": (WeekArgs, get_team_allocation, "Planned vs actual allocation for your team."),
}

TOOLS = {
    "get_my_projects": (NoArgs, get_my_projects, "List projects you are allocated to."),
    "search_tasks": (SearchArgs, search_tasks, "Search tasks you can book time against."),
    "get_timesheet": (WeekArgs, get_timesheet, "Show a week's timesheet, status and totals."),
    "preview_time_booking": (BookArgs, preview_time_booking, "Propose booking hours to tasks; returns a preview needing user confirmation."),
    "preview_entry_change": (ChangeArgs, preview_entry_change, "Propose editing or deleting specific draft entries."),
    "preview_adhoc_task": (AdhocArgs, preview_adhoc_task, "Propose creating an ad hoc task on an allocated project."),
    "preview_submission": (WeekArgs, preview_submission, "Propose submitting a week for approval."),
    "preview_recall": (WeekArgs, preview_recall, "Propose recalling a submitted week."),
    "preview_undo": (UndoArgs, preview_undo, "Propose undoing the last chat change."),
}


def tools_for(scope):
    """Role-filtered registry: an employee's model never even sees manager tools."""
    reg = dict(TOOLS)
    if scope.is_manager or scope.is_admin:
        reg.update(MANAGER_TOOLS)
    return reg


def tool_schemas(scope=None):
    reg = tools_for(scope) if scope is not None else TOOLS
    return [{"name": n, "description": d, "input_schema": m.model_json_schema()} for n, (m, _f, d) in reg.items()]


def run_tool(ctx: Ctx, name: str, raw_args: dict) -> dict:
    reg = tools_for(ctx.scope)
    if name not in reg:
        raise ToolRejected(name)
    model, fn, _ = reg[name]
    try:
        args = model.model_validate(raw_args if isinstance(raw_args, dict) else {})
    except ValidationError:
        return {"type": "error", "message": "Those arguments were not valid. Please rephrase your request."}
    try:
        with transaction.atomic():
            return fn(ctx, args)
    except ValueError as e:
        return {"type": "error", "message": str(e)}
