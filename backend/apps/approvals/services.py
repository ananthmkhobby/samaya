"""Timesheet workflow state machine (REQUIREMENTS §6). Every transition runs in one transaction:
lock row -> verify actor/state/revision -> mutate -> immutable event + snapshot -> audit -> outbox notification."""
import datetime

from django.db import transaction
from django.utils import timezone
from psycopg.types.range import Range

from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden, NotFound
from apps.compliance.deadlines import Availability, correction_deadline, deadlines
from apps.notifications.services import notify
from apps.organisation.models import Employee, ReportingAssignment
from apps.organisation.selectors import employees_for
from apps.timesheets.models import Timesheet
from apps.timesheets.services import sheet_view
from apps.workcal.models import LeaveRecord

from .models import ApprovalEvent, Delegation, PeriodLock, TimesheetRevision

TRANSITIONS = {  # action -> (allowed from, to)
    "submit": ({Timesheet.DRAFT, Timesheet.RETURNED, Timesheet.REOPENED}, Timesheet.SUBMITTED),
    "recall": ({Timesheet.SUBMITTED}, Timesheet.DRAFT),
    "approve": ({Timesheet.SUBMITTED}, Timesheet.APPROVED),
    "return": ({Timesheet.SUBMITTED}, Timesheet.RETURNED),
    "reopen": ({Timesheet.APPROVED, Timesheet.LOCKED}, Timesheet.REOPENED),
    "lock": ({Timesheet.APPROVED}, Timesheet.LOCKED),
}


def period_locked(org_id, week_start) -> bool:
    return PeriodLock.objects.filter(organisation_id=org_id, week_start=week_start).exists()


# ---- who may approve -------------------------------------------------------------------------------------------
def approvable_employee_ids(scope):
    """Employees whose sheets this actor may approve/return: own direct reports, reports of managers who delegated to
    them today, and reports of their own managers-on-leave (escalation). Admins: everyone but themselves."""
    if scope.is_admin:
        return Employee.objects.filter(organisation_id=scope.organisation_id).exclude(id=scope.employee_id).values("id")
    if not scope.is_manager:
        return Employee.objects.none().values("id")
    today = scope.today
    managers = {scope.employee_id}
    managers |= set(Delegation.objects.filter(delegate_id=scope.employee_id, effective__contains=today).values_list("manager_id", flat=True))
    my_reports = ReportingAssignment.objects.filter(manager_id=scope.employee_id, effective__contains=today).values("employee_id")
    managers |= set(LeaveRecord.objects.filter(employee_id__in=my_reports, date=today, status=LeaveRecord.APPROVED)
                    .values_list("employee_id", flat=True))              # absent subordinate managers escalate to me
    lines = ReportingAssignment.objects.filter(manager_id__in=managers, effective__contains=today).values("employee_id")
    return Employee.objects.filter(id__in=lines).exclude(id=scope.employee_id).values("id")


def pending_for(scope):
    return Timesheet.objects.filter(status=Timesheet.SUBMITTED, employee_id__in=approvable_employee_ids(scope)) \
        .select_related("employee").order_by("latest_submitted_at")


# ---- helpers ---------------------------------------------------------------------------------------------------
def _load(sheet_id) -> Timesheet:
    try:
        sheet = Timesheet.objects.select_for_update(of=("self",)).select_related("employee__organisation").filter(pk=sheet_id).first()
    except Exception:
        sheet = None
    if sheet is None:
        raise NotFound("Not found.")
    return sheet


def _check(sheet, action, expected_revision):
    frm, _to = TRANSITIONS[action]
    if sheet.revision != expected_revision:
        raise Conflict("The timesheet changed since you loaded it; reload.", code="stale_revision")
    if sheet.status not in frm:
        raise Conflict(f"Cannot {action} a timesheet that is {sheet.status}.", code="invalid_transition")


def _transition(scope, sheet, action, reason="", kind=None):
    frm_status = sheet.status
    sheet.status = TRANSITIONS[action][1]
    sheet.revision += 1
    ApprovalEvent.objects.create(timesheet=sheet, employee=sheet.employee, actor_id=scope.employee_id if scope else None,
                                 action=action, from_status=frm_status, to_status=sheet.status, revision=sheet.revision, reason=reason)
    if kind:
        snap = sheet_view(sheet)
        snap["manager_id"] = _manager_id(sheet.employee, scope.today if scope else timezone.localdate())
        snap["policy_version"] = sheet.policy_version
        TimesheetRevision.objects.create(timesheet=sheet, revision=sheet.revision, kind=kind, snapshot=snap)
    audit.record(scope.user_id if scope else None, f"timesheet.{action}", "Timesheet", sheet.id,
                 {"status": frm_status, "revision": sheet.revision - 1}, {"status": sheet.status, "revision": sheet.revision, "reason": reason})


def _manager_id(emp, today):
    line = ReportingAssignment.objects.filter(employee=emp, effective__contains=today).first()
    return str(line.manager_id) if line else None


def _require_reason(reason, what):
    if not (reason or "").strip():
        raise DomainError(f"A reason is required to {what}.", {"reason": ["required"]}, code="reason_required")


# ---- employee actions ------------------------------------------------------------------------------------------
@transaction.atomic
def submit(scope, sheet_id, expected_revision, reason="") -> Timesheet:
    sheet = _load(sheet_id)
    if sheet.employee_id != scope.employee_id:
        raise NotFound("Not found.")
    _check(sheet, "submit", expected_revision)
    emp, org = sheet.employee, sheet.employee.organisation
    if sheet.status != Timesheet.REOPENED and period_locked(org.id, sheet.week_start):
        raise Conflict("This period is closed.", code="period_locked")
    view = sheet_view(sheet)
    s = view["summary"]
    if not sheet.exempt and not view["entries"] and s["credited_minutes"] == 0:
        raise DomainError("There is nothing to submit.", code="empty_timesheet")
    if org.shortage_policy == "block" and s["shortage_minutes"] > 0:
        raise DomainError(f"Shortage of {s['shortage_minutes']} minutes blocks submission under policy.", code="shortage_blocked")
    if (s["shortage_minutes"] > 0 or s["overtime_minutes"] > 0) and not (reason or "").strip():
        raise DomainError("A reason is required for shortage or overtime.", {"reason": ["required"]}, code="reason_required")

    now = timezone.now()
    av = Availability(emp, sheet.week_start)
    orig, eff = deadlines(emp, sheet.week_start, av)
    sheet.original_deadline, sheet.effective_deadline = orig, eff
    if sheet.first_submitted_at is None:
        sheet.first_submitted_at = now
        sheet.late = now > eff
    sheet.latest_submitted_at = now
    sheet.correction_due = None
    sheet.policy_version = org.policy_version
    action_reason = reason or ""
    _transition(scope, sheet, "submit", action_reason, kind="submitted")
    sheet.save()
    mid = ReportingAssignment.objects.filter(employee=emp, effective__contains=scope.today).select_related("manager").first()
    if mid:
        notify(mid.manager, "submission", f"submitted:{sheet.id}:{sheet.revision}", "Timesheet submitted",
               f"{emp.name} submitted the timesheet for the week of {sheet.week_start}.", "/manager/approvals")
    return sheet


@transaction.atomic
def recall(scope, sheet_id, expected_revision) -> Timesheet:
    sheet = _load(sheet_id)
    if sheet.employee_id != scope.employee_id:
        raise NotFound("Not found.")
    _check(sheet, "recall", expected_revision)               # only while Submitted; never after approval
    _transition(scope, sheet, "recall")
    sheet.save()
    return sheet


# ---- approver actions ------------------------------------------------------------------------------------------
def _approver_check(scope, sheet):
    if sheet.employee_id == scope.employee_id:
        raise Forbidden("You cannot approve or return your own timesheet.")        # no self-approval, ever
    if approvable_employee_ids(scope).filter(id=sheet.employee_id).exists():
        return
    if employees_for(scope).filter(pk=sheet.employee_id).exists():
        raise Forbidden("You are not an authorised approver for this employee.")   # visible but not approvable
    raise NotFound("Not found.")                                                   # outside scope: no existence leak


@transaction.atomic
def approve(scope, sheet_id, expected_revision) -> Timesheet:
    sheet = _load(sheet_id)
    _approver_check(scope, sheet)
    _check(sheet, "approve", expected_revision)               # concurrent approvers: loser gets 409 (T11)
    _transition(scope, sheet, "approve", kind="approved")
    sheet.save()
    notify(sheet.employee, "approval", f"approved:{sheet.id}:{sheet.revision}", "Timesheet approved",
           f"Your timesheet for the week of {sheet.week_start} was approved.", f"/me/timesheet?week={sheet.week_start}")
    return sheet


@transaction.atomic
def return_sheet(scope, sheet_id, expected_revision, reason) -> Timesheet:
    _require_reason(reason, "return a timesheet")
    sheet = _load(sheet_id)
    _approver_check(scope, sheet)
    _check(sheet, "return", expected_revision)
    now = timezone.now()
    sheet.correction_due = correction_deadline(sheet.employee, now)
    _transition(scope, sheet, "return", reason.strip())
    sheet.save()
    notify(sheet.employee, "return", f"returned:{sheet.id}:{sheet.revision}", "Timesheet returned",
           f"Your timesheet for the week of {sheet.week_start} needs correction.", f"/me/timesheet?week={sheet.week_start}")
    return sheet


def bulk_approve(scope, items) -> dict:
    """Explicit list only. Each item is its own savepoint; exceptions stay pending with a reason (T31)."""
    if not items or len(items) > 200:
        raise DomainError("Provide between 1 and 200 timesheets.")
    approved, exceptions = [], {}
    for it in items:
        try:
            with transaction.atomic():
                approve(scope, it["id"], it["expected_revision"])
            approved.append(str(it["id"]))
        except DomainError as e:
            exceptions[str(it["id"])] = e.code
    return {"approved": approved, "exceptions": exceptions}


# ---- admin / finance -------------------------------------------------------------------------------------------
@transaction.atomic
def reopen(scope, sheet_id, expected_revision, reason) -> Timesheet:
    if not scope.is_admin:
        raise Forbidden("Only administrators can reopen a timesheet.")
    _require_reason(reason, "reopen a timesheet")
    sheet = _load(sheet_id)
    if sheet.employee_id == scope.employee_id:
        raise Forbidden("You cannot reopen your own timesheet.")
    _check(sheet, "reopen", expected_revision)
    _transition(scope, sheet, "reopen", reason.strip())     # prior approved snapshot stays in TimesheetRevision
    sheet.save()
    notify(sheet.employee, "reopen", f"reopened:{sheet.id}:{sheet.revision}", "Timesheet reopened",
           f"Your timesheet for the week of {sheet.week_start} was reopened for correction.", f"/me/timesheet?week={sheet.week_start}")
    return sheet


@transaction.atomic
def lock_period(scope, week_start: datetime.date, reason="") -> int:
    if not scope.is_admin:
        raise Forbidden("Only administrators can close periods.")
    if week_start.weekday() != 0:
        raise DomainError("week_start must be a Monday.")
    _lock, created = PeriodLock.objects.get_or_create(organisation_id=scope.organisation_id, week_start=week_start,
                                                      defaults={"locked_by_id": scope.employee_id, "reason": reason[:300]})
    n = 0
    for sid in Timesheet.objects.filter(employee__organisation_id=scope.organisation_id, week_start=week_start,
                                        status=Timesheet.APPROVED).values_list("id", flat=True):
        sheet = _load(sid)
        _transition(scope, sheet, "lock", reason, kind=None)
        sheet.save()
        n += 1
    audit.record(scope.user_id, "period.lock", "PeriodLock", _lock.id, None, {"week_start": week_start, "sheets_locked": n})
    return n


@transaction.atomic
def unlock_period(scope, week_start, reason) -> None:
    if not scope.is_admin:
        raise Forbidden("Only administrators can reopen periods.")
    _require_reason(reason, "unlock a period")
    deleted, _ = PeriodLock.objects.filter(organisation_id=scope.organisation_id, week_start=week_start).delete()
    if not deleted:
        raise NotFound("Period is not locked.")
    audit.record(scope.user_id, "period.unlock", "PeriodLock", str(week_start), None, {"reason": reason})


@transaction.atomic
def create_delegation(scope, delegate_id, start, end) -> Delegation:
    if not scope.is_manager:
        raise Forbidden("Only managers can delegate.")
    delegate = Employee.objects.filter(pk=delegate_id, organisation_id=scope.organisation_id, status=Employee.ACTIVE).first()
    if delegate is None or delegate.id == scope.employee_id:
        raise DomainError("Invalid delegate.", {"delegate_id": ["invalid"]})
    if end < start:
        raise DomainError("end must not be before start.")
    d = Delegation.objects.create(manager_id=scope.employee_id, delegate=delegate,
                                  effective=Range(start, end + datetime.timedelta(days=1), "[)"))
    audit.record(scope.user_id, "delegation.create", "Delegation", d.id, None,
                 {"delegate_id": str(delegate.id), "start": start, "end": end})
    return d
