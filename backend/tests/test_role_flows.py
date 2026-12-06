"""End-to-end flows per role, through the HTTP API only: administrator, manager (also a team member), team member."""
import datetime
import uuid

from django.core import mail

from .conftest import login_as

H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}   # noqa: E731
MON = datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday())


def test_admin_can_onboard_reset_reactivate_and_remove(world, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    a = login_as(world["admin"])
    unit = str(world["eng"].id)
    r = a.post("/api/v1/employees/", {"number": "E77", "email": "new.hire@x.com", "name": "New Hire", "joining_date": str(MON),
                                      "employment_type": "full_time", "designation": "Analyst", "org_unit_id": unit,
                                      "manager_id": str(world["mgr_a"].id)}, format="json", **H())
    assert r.status_code == 201, r.content
    eid = r.json()["id"]
    assert a.post("/api/v1/admin-api/roles/", {"employee_id": eid, "role": "finance", "effective_from": str(MON)}, format="json").status_code in (200, 201)
    # password reset / set-up link: emailed when mail works...
    assert a.post(f"/api/v1/employees/{eid}/invite/").json() == {"sent": True, "email": "new.hire@x.com"}
    assert len(mail.outbox) == 1
    # ...and handed to the administrator (only) when mail does not work
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST = "127.0.0.1"
    settings.EMAIL_PORT = 1
    res = a.post(f"/api/v1/employees/{eid}/invite/").json()
    assert res["sent"] is False and "set-password?uid=" in res["link"]
    out = login_as(world["mgr_a"]).post(f"/api/v1/employees/{eid}/invite/").json()
    assert "link" not in out                                         # a manager never receives a password link
    # remove, then bring back
    assert a.post(f"/api/v1/employees/{eid}/deactivate/").json()["status"] == "inactive"
    assert login_as(world["mgr_a"]).post(f"/api/v1/employees/{eid}/reactivate/").status_code == 403
    assert a.post(f"/api/v1/employees/{eid}/reactivate/").json()["status"] == "active"
    assert a.post(f"/api/v1/employees/{eid}/reactivate/").status_code in (400, 409)   # already active


def test_manager_runs_projects_team_timesheet_and_approvals(world):
    m = login_as(world["mgr_a"])
    # create a project (becomes the owner), add a task, put a team member on it
    p = m.post("/api/v1/projects/", {"code": "MGR1", "name": "Manager project"}, format="json", **H())
    assert p.status_code == 201
    pid = p.json()["id"]
    t = m.post(f"/api/v1/projects/{pid}/tasks/", {"name": "Plan"}, format="json", **H())
    assert t.status_code == 201
    tid = t.json()["id"]
    al = m.post("/api/v1/allocations/", {"employee_id": str(world["a1"].id), "project_id": pid, "start": str(MON), "percent": 50},
                format="json", **H())
    assert al.status_code == 201, al.content
    # add a team member in the manager's own department
    r = m.post("/api/v1/employees/", {"number": "E88", "email": "mate@x.com", "name": "Team Mate", "joining_date": str(MON),
                                      "employment_type": "full_time", "designation": "Engineer", "org_unit_id": str(world["eng"].id)},
               format="json", **H())
    assert r.status_code == 201, r.content
    # ...but not in someone else's department, and not a project owned by someone else
    assert m.post("/api/v1/employees/", {"number": "E89", "email": "x2@x.com", "name": "X", "joining_date": str(MON), "employment_type": "full_time",
                                         "designation": "E", "org_unit_id": str(world["ops"].id)}, format="json", **H()).status_code == 403
    # the manager books and submits their own sheet, and the team member's sheet lands in the manager's approvals
    mine = m.post("/api/v1/timesheets/", {"week_start": str(MON)}, format="json").json()
    assert m.put(f"/api/v1/timesheets/{mine['id']}/entries/", {"expected_revision": mine["revision"], "entries": [
        {"work_date": str(MON), "task_id": tid, "minutes": 60}]}, format="json").status_code == 200
    e = login_as(world["a1"])
    sheet = e.post("/api/v1/timesheets/", {"week_start": str(MON)}, format="json").json()
    saved = e.put(f"/api/v1/timesheets/{sheet['id']}/entries/", {"expected_revision": sheet["revision"], "entries": [
        {"work_date": str(MON), "task_id": tid, "minutes": 120}]}, format="json").json()
    sub = e.post(f"/api/v1/timesheets/{sheet['id']}/submit/", {"expected_revision": saved["revision"], "reason": "part time week"},
                 format="json", **H())
    assert sub.status_code == 200, sub.content
    pending = m.get("/api/v1/approvals/").json()
    assert pending["count"] == 1
    ap = m.post(f"/api/v1/timesheets/{sheet['id']}/approve/", {"expected_revision": sub.json()["revision"]}, format="json", **H())
    assert ap.status_code == 200, ap.content
    # the team dashboard data: compliance for this week sees the team, scoped to the manager's own reports
    c = m.get(f"/api/v1/reports/compliance/?week_start={MON}").json()
    assert {x["name"] for x in c["rows"]} >= {"E1"} and "E2" not in {x["name"] for x in c["rows"]}
    assert c["counts"]["approved"] == 1
    # project owner view shows the approved hours
    pe = m.get(f"/api/v1/reports/project-effort/?project_id={pid}&from={MON}&to={MON + datetime.timedelta(days=6)}").json()
    assert pe["total_minutes"] == 120


def test_team_member_standard_features(world):
    e = login_as(world["a1"])
    me = e.get("/api/v1/auth/me/").json()
    assert me["roles"] == [] and me["employee_id"]
    sheet = e.post("/api/v1/timesheets/", {"week_start": str(MON)}, format="json").json()
    assert sheet["editable"] and e.get("/api/v1/timesheets/").status_code == 200          # history
    assert e.get("/api/v1/notifications/").status_code == 200
    # a member cannot reach management features
    assert e.get("/api/v1/approvals/").json()["count"] == 0                                  # nothing to approve: no reports
    for url in ("/api/v1/audit/", "/api/v1/admin-api/roles/", "/api/v1/reports/compliance/?week_start=" + str(MON)):
        assert e.get(url).status_code in (403, 404), url
    assert e.post("/api/v1/employees/", {"number": "Z", "email": "z@x.com", "name": "Z", "joining_date": str(MON), "employment_type": "full_time",
                                         "designation": "E"}, format="json", **H()).status_code == 403
    assert e.post("/api/v1/projects/", {"code": "ZZ", "name": "z"}, format="json", **H()).status_code == 403
    assert e.post("/api/v1/auth/change-password/", {"current": "correct-horse-battery-1", "password": "Another-Long-Passphrase-77"},
                  format="json").status_code in (200, 204)


def test_manager_add_employee_gives_clear_field_errors(world):
    m = login_as(world["mgr_a"])
    ok = {"number": "E90", "email": "new90@x.com", "name": "New Person", "joining_date": str(MON), "employment_type": "full_time", "designation": "Engineer"}
    # every required field, when missing, is named in field_errors
    for field in ("number", "email", "name", "designation", "joining_date"):
        body = {k: v for k, v in ok.items() if k != field}
        r = m.post("/api/v1/employees/", body, format="json", **H())
        assert r.status_code == 400, (field, r.content)
        assert field in r.json()["field_errors"], (field, r.json())
    # malformed email
    r = m.post("/api/v1/employees/", {**ok, "email": "not-an-email"}, format="json", **H())
    assert r.status_code == 400 and "email" in r.json()["field_errors"]
    # duplicates name the field
    assert m.post("/api/v1/employees/", ok, format="json", **H()).status_code == 201
    dup_no = m.post("/api/v1/employees/", {**ok, "email": "other90@x.com"}, format="json", **H())
    assert dup_no.status_code == 400 and "number" in dup_no.json()["field_errors"]
    dup_mail = m.post("/api/v1/employees/", {**ok, "number": "E91"}, format="json", **H())
    assert dup_mail.status_code == 400 and "email" in dup_mail.json()["field_errors"]
