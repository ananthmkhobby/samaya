import datetime
import uuid

import pytest
from django.db import DatabaseError, IntegrityError, transaction

from apps.approvals.models import ApprovalEvent, TimesheetRevision
from apps.compliance import reminders
from apps.compliance.deadlines import deadlines
from apps.compliance.leave_sheets import generate_leave_only_sheets
from apps.notifications.models import Notification, Outbox
from apps.notifications.services import process_outbox
from apps.timesheets.models import Timesheet
from .conftest import MONDAY, login_as

pytestmark = pytest.mark.django_db
UTC = datetime.UTC
D = lambda n: MONDAY + datetime.timedelta(days=n)
H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}


def leave(world, who, day, by="mgr_a", minutes=480):
    r = login_as(world[by]).post("/api/v1/leave-records/", {"employee_id": str(world[who].id), "date": day.isoformat(),
                                                            "minutes": minutes, "leave_type": "annual"}, format="json")
    assert r.status_code == 201, r.data


def book_full_week(world, work, who="a1", week=MONDAY, minutes=480):
    c = login_as(world[who])
    sheet = c.post("/api/v1/timesheets/", {"week_start": week.isoformat()}, format="json").data
    es = [{"work_date": (week + datetime.timedelta(days=i)).isoformat(), "task_id": str(work["ta"].id), "minutes": minutes}
          for i in range(5)]
    r = c.put(f"/api/v1/timesheets/{sheet['id']}/entries/", {"expected_revision": sheet["revision"], "entries": es}, format="json")
    assert r.status_code == 200, r.data
    return c, r.data


def act(client, sheet, action, rev=None, reason=""):
    return client.post(f"/api/v1/timesheets/{sheet['id']}/{action}/", {"expected_revision": rev or sheet["revision"], "reason": reason},
                       format="json", **H())


def submitted(world, work, who="a1"):
    c, sheet = book_full_week(world, work, who)
    r = act(c, sheet, "submit")
    assert r.status_code == 200, r.data
    return c, r.data


# ---------------- deadlines (T04, T05, holiday) ----------------
def test_T04_friday_leave_due_monday_1800(world):
    leave(world, "a1", D(4))
    orig, eff = deadlines(world["a1"], MONDAY)
    assert orig.isoformat().startswith("2026-12-04T18:00") and eff.isoformat().startswith("2026-12-07T18:00")


def test_T05_friday_and_monday_leave_due_tuesday(world):
    leave(world, "a1", D(4))
    leave(world, "a1", D(7))
    assert deadlines(world["a1"], MONDAY)[1].isoformat().startswith("2026-12-08T18:00")


def test_company_holiday_friday_moves_to_next_working_day(world):
    login_as(world["admin"]).post("/api/v1/holidays/", {"date": D(4).isoformat(), "name": "Fest"}, format="json")
    assert deadlines(world["a1"], MONDAY)[1].isoformat().startswith("2026-12-07T18:00")


def test_no_leave_deadline_unchanged(world):
    o, e = deadlines(world["a1"], MONDAY)
    assert o == e and o.isoformat().startswith("2026-12-04T18:00")


# ---------------- workflow ----------------
def test_submit_approve_flow_snapshots_and_notifies(world, work):
    c, sheet = submitted(world, work)
    assert sheet["status"] == "submitted" and sheet["revision"] > 1
    assert Timesheet.objects.get(pk=sheet["id"]).first_submitted_at is not None
    ma = login_as(world["mgr_a"])
    pend = ma.get("/api/v1/approvals/").data["results"]
    assert [p["id"] for p in pend] == [sheet["id"]]
    assert Notification.objects.filter(recipient=world["mgr_a"], event="submission").count() == 1
    r = act(ma, sheet, "approve")
    assert r.status_code == 200 and r.data["status"] == "approved"
    assert Notification.objects.filter(recipient=world["a1"], event="approval").count() == 1
    kinds = set(TimesheetRevision.objects.filter(timesheet_id=sheet["id"]).values_list("kind", flat=True))
    assert kinds == {"submitted", "approved"}
    assert c.get(f"/api/v1/timesheets/{sheet['id']}/revisions/").status_code == 200


def test_T10_return_requires_reason_then_resubmit(world, work):
    c, sheet = submitted(world, work)
    ma = login_as(world["mgr_a"])
    assert act(ma, sheet, "return").status_code == 400                                 # reason mandatory
    r = act(ma, sheet, "return", reason="Task B hours look wrong")
    assert r.status_code == 200 and r.data["status"] == "returned"
    assert Timesheet.objects.get(pk=sheet["id"]).correction_due is not None
    assert Notification.objects.filter(recipient=world["a1"], event="return").exists()
    rev = r.data["revision"]
    assert act(c, r.data, "submit", rev).status_code == 200                           # edit-free resubmission allowed
    ev = list(ApprovalEvent.objects.filter(timesheet_id=sheet["id"]).order_by("created_at").values_list("action", flat=True))
    assert ev == ["submit", "return", "submit"]
    assert TimesheetRevision.objects.filter(timesheet_id=sheet["id"], kind="submitted").count() == 2   # history retained


def test_T11_stale_or_double_approval_rejected(world, work):
    _c, sheet = submitted(world, work)
    ma, admin = login_as(world["mgr_a"]), login_as(world["admin"])
    assert act(ma, sheet, "approve").status_code == 200
    r = act(admin, sheet, "approve")                      # second approver, same (now stale) revision
    assert r.status_code == 409
    assert ApprovalEvent.objects.filter(timesheet_id=sheet["id"], action="approve").count() == 1


def test_no_self_approval_and_scope(world, work):
    admin_c, sheet = submitted(world, work, who="admin")
    assert act(admin_c, sheet, "approve").status_code in (403, 404)                    # nobody approves own sheet
    assert not Timesheet.objects.filter(pk=sheet["id"], status="approved").exists()
    _c, s2 = submitted(world, work, who="a1")
    assert act(login_as(world["mgr_b"]), s2, "approve").status_code == 404           # other team's manager
    assert act(login_as(world["a1"]), s2, "approve").status_code in (403, 404)       # employee
    with pytest.raises(IntegrityError), transaction.atomic():                         # DB-level guard
        ApprovalEvent.objects.create(timesheet_id=s2["id"], employee=world["a1"], actor=world["a1"], action="approve",
                                     from_status="submitted", to_status="approved", revision=99)


def test_recall_only_before_approval(world, work):
    c, sheet = submitted(world, work)
    r = act(c, sheet, "recall")
    assert r.status_code == 200 and r.data["status"] == "draft"
    c2, s2 = submitted(world, work, who="b1")
    act(login_as(world["mgr_b"]), s2, "approve")
    cur = Timesheet.objects.get(pk=s2["id"])
    assert act(c2, s2, "recall", cur.revision).status_code == 409


def test_employee_cannot_submit_stale_or_others(world, work):
    c, sheet = book_full_week(world, work)
    assert act(c, sheet, "submit", rev=sheet["revision"] + 5).status_code == 409
    assert act(login_as(world["b1"]), sheet, "submit").status_code == 404


def test_shortage_requires_reason_and_block_policy(world, work):
    c, sheet = book_full_week(world, work, minutes=360)          # 30h of 40h
    r = act(c, sheet, "submit")
    assert r.status_code == 400 and r.data["code"] == "reason_required"
    assert act(c, sheet, "submit", reason="Training day").status_code == 200
    org = world["org"]; org.shortage_policy = "block"; org.save()
    c2, s2 = book_full_week(world, work, who="b1", minutes=360)
    r = act(c2, s2, "submit", reason="x")
    assert r.status_code == 400 and r.data["code"] == "shortage_blocked"


def test_empty_sheet_cannot_be_submitted(world, work):
    c = login_as(world["a1"])
    sheet = c.post("/api/v1/timesheets/", {"week_start": MONDAY.isoformat()}, format="json").data
    assert act(c, sheet, "submit").status_code == 400


def test_T14_delegation_and_escalation(world, work):
    _c, sheet = submitted(world, work)
    mb = login_as(world["mgr_b"])
    assert act(mb, sheet, "approve").status_code == 404                                # not yet delegated
    today = datetime.date.today()
    r = login_as(world["mgr_a"]).post("/api/v1/delegations/", {"delegate_id": str(world["mgr_b"].id), "start": today.isoformat(),
                                                               "end": (today + datetime.timedelta(days=7)).isoformat()}, format="json")
    assert r.status_code == 201
    assert [p["id"] for p in mb.get("/api/v1/approvals/").data["results"]] == [sheet["id"]]
    assert act(mb, sheet, "approve").status_code == 200


def test_bulk_approve_exceptions_stay_pending(world, work):
    _c1, s1 = submitted(world, work, who="a1")
    c2, s2 = book_full_week(world, work, who="a1", week=MONDAY - datetime.timedelta(days=7))
    s2 = act(c2, s2, "submit").data
    ma = login_as(world["mgr_a"])
    r = ma.post("/api/v1/approvals/bulk-approve/", {"items": [{"id": s1["id"], "expected_revision": s1["revision"]},
                                                              {"id": s2["id"], "expected_revision": s2["revision"] - 1}]},
                format="json", **H())
    assert r.status_code == 200
    assert r.data["approved"] == [s1["id"]] and r.data["exceptions"] == {s2["id"]: "stale_revision"}
    assert Timesheet.objects.get(pk=s2["id"]).status == "submitted"


# ---------------- period control (T17) ----------------
def test_T17_lock_reopen_edit_cycle(world, work):
    c, sheet = submitted(world, work)
    ma, admin = login_as(world["mgr_a"]), login_as(world["admin"])
    approved = act(ma, sheet, "approve").data
    assert admin.post(f"/api/v1/periods/{MONDAY}/lock/", {"reason": "month end"}, format="json").data["sheets_locked"] == 1
    locked = Timesheet.objects.get(pk=sheet["id"])
    assert locked.status == "locked"
    r = c.put(f"/api/v1/timesheets/{sheet['id']}/entries/", {"expected_revision": locked.revision, "entries": []}, format="json")
    assert r.status_code == 409 and r.data["code"] == "not_editable"
    assert act(admin, approved, "reopen", locked.revision).status_code == 400          # reason required
    r = act(admin, approved, "reopen", locked.revision, reason="Wrong task")
    assert r.status_code == 200 and r.data["status"] == "reopened"
    assert login_as(world["mgr_a"]).post(f"/api/v1/timesheets/{sheet['id']}/reopen/",
                                         {"expected_revision": r.data["revision"], "reason": "x"}, format="json", **H()).status_code == 403
    assert TimesheetRevision.objects.filter(timesheet_id=sheet["id"], kind="approved").exists()   # prior approval preserved
    assert c.put(f"/api/v1/timesheets/{sheet['id']}/entries/", {"expected_revision": r.data["revision"], "entries": []},
                 format="json").status_code == 200


def test_period_lock_blocks_new_submission_and_non_admin(world, work):
    assert login_as(world["mgr_a"]).post(f"/api/v1/periods/{MONDAY}/lock/", {}, format="json").status_code == 403
    login_as(world["admin"]).post(f"/api/v1/periods/{MONDAY}/lock/", {}, format="json")
    c, sheet = book_full_week(world, work) if False else (login_as(world["a1"]), None)
    sheet = c.post("/api/v1/timesheets/", {"week_start": MONDAY.isoformat()}, format="json").data
    r = c.put(f"/api/v1/timesheets/{sheet['id']}/entries/", {"expected_revision": sheet["revision"], "entries": []}, format="json")
    assert r.status_code == 409 and r.data["code"] == "period_locked"


def test_workflow_tables_are_append_only(world, work):
    _c, sheet = submitted(world, work)
    with pytest.raises(DatabaseError), transaction.atomic():
        ApprovalEvent.objects.filter(timesheet_id=sheet["id"]).update(reason="forged")
    with pytest.raises(DatabaseError), transaction.atomic():
        TimesheetRevision.objects.filter(timesheet_id=sheet["id"]).delete()


# ---------------- LV-04 leave-only sheets (T06) ----------------
def test_T06_three_weeks_leave_generates_exempt_sheets_idempotently(world):
    for w in range(3):
        for d in range(5):
            leave(world, "a1", D(7 * w + d))
    now = datetime.datetime(2027, 1, 20, tzinfo=UTC)
    created = [generate_leave_only_sheets(MONDAY + datetime.timedelta(weeks=w), now) for w in range(3)]
    assert created == [1, 1, 1]
    again = [generate_leave_only_sheets(MONDAY + datetime.timedelta(weeks=w), now) for w in range(3)]
    assert again == [0, 0, 0]                                                           # idempotent
    sheets = Timesheet.objects.filter(employee=world["a1"])
    assert sheets.count() == 3 and all(s.exempt and s.source == "system" and s.status == "draft" for s in sheets)
    assert not Timesheet.objects.filter(employee=world["b1"]).exists()


def test_leave_sheet_auto_approve_policy_off_by_default_and_on_when_enabled(world):
    for d in range(5):
        leave(world, "a1", D(d))
    now = datetime.datetime(2027, 1, 20, tzinfo=UTC)
    org = world["org"]; org.auto_approve_leave_only = True; org.save()
    generate_leave_only_sheets(MONDAY, now)
    s = Timesheet.objects.get(employee=world["a1"])
    assert s.status == "approved" and ApprovalEvent.objects.get(timesheet=s).actor is None   # system actor


def test_partial_week_leave_is_not_exempt(world):
    leave(world, "a1", D(4))
    assert generate_leave_only_sheets(MONDAY, datetime.datetime(2027, 1, 20, tzinfo=UTC)) == 0


# ---------------- reminders / outbox (T15) ----------------
PRE = datetime.datetime(2026, 12, 4, 5, 0, tzinfo=UTC)         # Fri 10:30 IST, inside the 24h pre-deadline window


def test_T15_reminder_scan_is_idempotent(world):
    s1 = reminders.scan(PRE)
    n1 = Notification.objects.filter(recipient=world["a1"]).count()
    o1 = Outbox.objects.count()
    assert s1["pre"] >= 1 and n1 >= 1
    reminders.scan(PRE)
    reminders.scan(PRE + datetime.timedelta(minutes=15))
    assert Notification.objects.filter(recipient=world["a1"]).count() == n1 and Outbox.objects.count() == o1


def test_reminders_suppressed_in_quiet_hours_during_leave_and_after_submission(world, work):
    quiet = datetime.datetime(2026, 12, 4, 17, 0, tzinfo=UTC)      # 22:30 IST
    assert reminders.scan(quiet)["suppressed"] > 0 and Notification.objects.count() == 0
    leave(world, "a1", D(4))                                       # approved leave today (Fri 4 Dec)
    reminders.scan(PRE)
    assert not Notification.objects.filter(recipient=world["a1"]).exists()
    assert Notification.objects.filter(recipient=world["b1"]).exists()
    submitted(world, work, who="b1")
    Notification.objects.filter(recipient=world["b1"]).delete()
    reminders.scan(PRE)
    cur = Notification.objects.filter(recipient=world["b1"], dedupe_key__endswith=str(MONDAY))
    assert not cur.exists()                                        # completed sheet: no reminder for that week


def test_overdue_then_escalation_to_manager(world):
    after = datetime.datetime(2026, 12, 7, 5, 0, tzinfo=UTC)       # Mon, >48h after Fri 18:00 IST
    reminders.scan(after)
    assert Notification.objects.filter(recipient=world["a1"], event="reminder_overdue").exists()
    assert Notification.objects.filter(recipient=world["mgr_a"], event="reminder_escalation").exists()


def test_manual_reminder_scoped_and_deduped(world):
    ma = login_as(world["mgr_a"])
    body = {"employee_ids": [str(world["a1"].id)], "week_start": MONDAY.isoformat()}
    assert ma.post("/api/v1/reminders/", body, format="json").data["sent"] == [str(world["a1"].id)]
    assert ma.post("/api/v1/reminders/", body, format="json").data["skipped_duplicate"] == [str(world["a1"].id)]
    assert ma.post("/api/v1/reminders/", {**body, "employee_ids": [str(world["b1"].id)]}, format="json").status_code == 404
    assert login_as(world["a1"]).post("/api/v1/reminders/", body, format="json").status_code == 403


def test_outbox_retry_backoff_and_dead_letter(world):
    from django.utils import timezone
    reminders.scan(PRE)
    total = Outbox.objects.count()
    assert total > 0

    def boom(row):
        raise RuntimeError("smtp down")
    t0 = timezone.now() + datetime.timedelta(minutes=1)
    r = process_outbox(send=boom, now=t0)
    assert r["sent"] == 0 and r["failed"] == total
    row = Outbox.objects.first()
    assert row.attempts == 1 and row.next_attempt_at > t0 and row.status == "pending"
    assert process_outbox(send=lambda r: None, now=t0)["sent"] == 0                    # not due yet (backoff)
    assert process_outbox(send=lambda r: None, now=t0 + datetime.timedelta(hours=1))["sent"] == total
    assert process_outbox(send=lambda r: None, now=t0 + datetime.timedelta(hours=2))["sent"] == 0   # never re-sent


def test_outbox_dead_letters_after_max_attempts(world):
    from django.utils import timezone
    reminders.scan(PRE)

    def boom(row):
        raise RuntimeError("smtp down")
    t = timezone.now() + datetime.timedelta(minutes=1)
    for _ in range(6):
        t += datetime.timedelta(days=1)
        process_outbox(send=boom, now=t)
    assert not Outbox.objects.filter(status="pending").exists() and Outbox.objects.filter(status="failed").exists()


def test_inbox_is_private_and_mark_read(world):
    reminders.scan(PRE)
    c = login_as(world["a1"])
    data = c.get("/api/v1/notifications/").data
    assert data["unread"] >= 1 and all(n["read"] is False for n in data["results"])
    nid = data["results"][0]["id"]
    assert c.post(f"/api/v1/notifications/{nid}/read/").status_code == 200
    assert c.get("/api/v1/notifications/").data["unread"] == data["unread"] - 1
    assert login_as(world["b1"]).post(f"/api/v1/notifications/{nid}/read/").status_code == 404   # not their notification


def test_celery_tasks_importable_and_singleton(world):
    from apps.compliance import tasks
    assert tasks.reminder_scan.run() is not None
    with tasks.singleton(99_001) as a:
        assert a is True
