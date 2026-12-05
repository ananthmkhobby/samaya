"""Trusted action gateway. The ONLY path from a proposal to a committed change.
Reached by a user's authenticated, CSRF-protected, idempotent HTTP call — never by model output."""
import datetime
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.approvals import services as wf
from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, NotFound
from apps.common.middleware import current_request_id
from apps.projects.services import create_adhoc_task
from apps.timesheets import services as ts

from . import booking
from .models import ActionExecution, ActionProposal


def get_proposal(scope, pk, lock=False) -> ActionProposal:
    qs = ActionProposal.objects.filter(actor_id=scope.employee_id)       # owner-only; others get 404
    if lock:
        qs = qs.select_for_update()
    try:
        return qs.get(pk=pk)
    except Exception:
        raise NotFound("Not found.")


def _entries(payload):
    return [{"work_date": datetime.date.fromisoformat(e["work_date"]), "task_id": uuid.UUID(e["task_id"]) if e["task_id"] else None,
             "activity_id": uuid.UUID(e["activity_id"]) if e["activity_id"] else None, "minutes": e["minutes"], "remarks": ""}
            for e in payload["entries"]]


def confirm(scope, proposal_id, idempotency_key: str, reason: str = "") -> dict:
    """Failure/expiry states must be persisted, so the work happens in a transaction that RETURNS the error to be raised
    after the commit (raising inside the atomic block would roll the state change back)."""
    out = _confirm_tx(scope, proposal_id, idempotency_key, reason)
    if isinstance(out, Exception):
        raise out
    return out


@transaction.atomic
def _confirm_tx(scope, proposal_id, idempotency_key, reason):
    p = get_proposal(scope, proposal_id, lock=True)
    # Repeated confirmation returns the original outcome (T24).
    if p.state == ActionProposal.SUCCEEDED:
        return {"state": p.state, "result": p.result, "replayed": True}
    if p.state == ActionProposal.CANCELLED:
        raise Conflict("This proposal was cancelled.", code="proposal_cancelled")
    if p.state in (ActionProposal.EXPIRED, ActionProposal.FAILED):
        raise Conflict("This proposal is no longer valid. Ask for a new preview.", code=f"proposal_{p.state}")
    if p.blocking or p.state != ActionProposal.AWAITING:
        raise Conflict("This proposal has blocking errors and cannot be confirmed.", code="proposal_blocked")
    if timezone.now() > p.expires_at:
        p.state = ActionProposal.EXPIRED
        p.save(update_fields=["state"])
        return Conflict("This proposal has expired. Ask for a new preview.", code="proposal_expired")
    if booking.canonical_hash(p.payload) != p.payload_hash:               # tamper / edit invalidates the preview
        raise Conflict("The proposal no longer matches what was previewed.", code="proposal_tampered")
    if p.required_reason and not reason.strip():
        raise DomainError("A reason is required to confirm this change.", {"reason": ["required"]}, code="reason_required")

    p.state = ActionProposal.EXECUTING
    p.save(update_fields=["state"])
    try:
        with transaction.atomic():                                        # savepoint: failure leaves no partial write
            result = _execute(scope, p, reason.strip())
    except (DomainError, IntegrityError) as e:
        p.state = ActionProposal.FAILED
        p.result = {"error": getattr(e, "code", "conflict"), "message": getattr(e, "message", "Conflict")}
        p.save(update_fields=["state", "result"])
        ActionExecution.objects.create(proposal=p, idempotency_key=idempotency_key, outcome="failed", result=p.result)
        return e if isinstance(e, DomainError) else Conflict("The change conflicts with existing data.")
    p.state, p.result = ActionProposal.SUCCEEDED, result
    p.save(update_fields=["state", "result"])
    ActionExecution.objects.create(proposal=p, idempotency_key=idempotency_key, outcome="succeeded", result=result)
    audit.record(scope.user_id, f"assistant.{p.kind}", "ActionProposal", p.id, None,
                 {"payload_hash": p.payload_hash, "sheet_id": str(p.sheet_id) if p.sheet_id else None, "correlation": current_request_id()})
    return {"state": p.state, "result": result, "replayed": False}


def _execute(scope, p: ActionProposal, reason: str) -> dict:
    pl = p.payload
    kind = p.kind
    if kind in ("time_booking", "entry_change", "undo"):
        ws = datetime.date.fromisoformat(pl["week_start"])
        sheet = ts.get_or_create_own_sheet(scope, ws)                      # re-checks ownership/employment at commit time
        if p.expected_revision == 0:
            if sheet.revision != 1 or sheet.entries.exists():
                raise Conflict("The timesheet changed after the preview; please request a new preview.", code="stale_revision")
            expected = sheet.revision
        else:
            if sheet.id != p.sheet_id or sheet.revision != p.expected_revision:
                raise Conflict("The timesheet changed after the preview; please request a new preview.", code="stale_revision")
            expected = p.expected_revision
        before = [{"work_date": e.work_date.isoformat(), "task_id": str(e.task_id) if e.task_id else None,
                   "activity_id": str(e.activity_id) if e.activity_id else None, "minutes": e.minutes} for e in sheet.entries.all()]
        updated = ts.replace_entries(scope, sheet.id, expected, _entries(pl))   # same validation as the grid, re-run now
        return {"sheet_id": str(updated.id), "revision": updated.revision, "week_start": pl["week_start"], "before_entries": before,
                "total_minutes": sum(e["minutes"] for e in pl["entries"])}
    if kind == "adhoc_task":
        t = create_adhoc_task(scope, uuid.UUID(pl["project_id"]), pl["name"])
        return {"task_id": str(t.id), "name": t.name}
    if kind in ("submission", "recall"):
        sheet = ts.Timesheet.objects.filter(pk=p.sheet_id, employee_id=scope.employee_id).first()
        if sheet is None or sheet.revision != p.expected_revision:
            raise Conflict("The timesheet changed after the preview; please request a new preview.", code="stale_revision")
        out = wf.submit(scope, sheet.id, p.expected_revision, reason) if kind == "submission" else wf.recall(scope, sheet.id, p.expected_revision)
        return {"sheet_id": str(out.id), "status": out.status, "revision": out.revision}
    raise DomainError("Unsupported action.", code="unsupported")


@transaction.atomic
def cancel(scope, proposal_id) -> dict:
    p = get_proposal(scope, proposal_id, lock=True)
    if p.state in (ActionProposal.AWAITING, ActionProposal.PROPOSED):
        p.state = ActionProposal.CANCELLED
        p.save(update_fields=["state"])
    elif p.state != ActionProposal.CANCELLED:
        raise Conflict(f"Cannot cancel a proposal that is {p.state}.", code="invalid_state")
    return {"state": p.state}
