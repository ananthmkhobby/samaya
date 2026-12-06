import datetime
import uuid

import pytest

from apps.allocations.models import Allocation
from apps.allocations.planning import planned_minutes
from apps.audit import services as audit
from apps.projects.models import Task
from apps.timesheets.models import Timesheet
from .conftest import MONDAY, login_as

pytestmark = pytest.mark.django_db
D = lambda n: MONDAY + datetime.timedelta(days=n)
H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}


def open_sheet(client, week=MONDAY):
    r = client.post("/api/v1/timesheets/", {"week_start": week.isoformat()}, format="json")
    assert r.status_code == 200, r.data
    return r.data


def put(client, sheet, entries, rev=None):
    return client.put(f"/api/v1/timesheets/{sheet['id']}/entries/",
                      {"expected_revision": rev or sheet["revision"], "entries": entries}, format="json")


def entry(day, task, minutes, **kw):
    return {"work_date": D(day).isoformat(), "task_id": str(task.id), "minutes": minutes, **kw}


def test_T03_32h_work_plus_8h_friday_leave_no_shortage(world, work):
    admin = login_as(world["admin"])
    r = admin.post("/api/v1/leave-records/", {"employee_id": str(world["mgr_a"].id), "date": D(4).isoformat(), "minutes": 480,
                                              "leave_type": "annual"}, format="json")
    assert r.status_code == 201, r.data
    # a1's manager (mgr_a) approves leave for a1
    ma = login_as(world["mgr_a"])
    assert ma.post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(4).isoformat(), "minutes": 480,
                                              "leave_type": "annual"}, format="json").status_code == 201
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    es = [entry(i, work["ta"], 480) for i in range(4)]            # Mon-Thu 8h = 32h
    r = put(c, sheet, es)
    assert r.status_code == 200, r.data
    s = r.data["summary"]
    assert (s["expected_minutes"], s["credited_minutes"], s["capacity_minutes"], s["shortage_minutes"]) == (2400, 480, 1920, 0)
    assert s["booked_minutes"] == 1920 and s["productive_minutes"] == 1920


def test_manual_leave_entry_does_not_double_count_credited_day(world, work):
    login_as(world["mgr_a"]).post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(4).isoformat(),
                                                             "minutes": 480, "leave_type": "annual"}, format="json")
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    es = [entry(i, work["ta"], 480) for i in range(4)] + [{"work_date": D(4).isoformat(), "activity_id": str(work["leave"].id), "minutes": 480}]
    s = put(c, sheet, es).data["summary"]
    assert s["accounted_minutes"] == 2400 and s["overtime_minutes"] == 0 and s["shortage_minutes"] == 0


def test_T09_shortage_and_overtime(world, work):
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    s = put(c, sheet, [entry(i, work["ta"], 360) for i in range(5)]).data["summary"]   # 30h
    assert s["shortage_minutes"] == 600 and s["overtime_minutes"] == 0
    sheet = open_sheet(c)
    s = put(c, sheet, [entry(i, work["ta"], 540) for i in range(5)]).data["summary"]   # 45h
    assert s["overtime_minutes"] == 300 and s["shortage_minutes"] == 0


def test_T07_holiday_precedence_over_leave(world, work):
    login_as(world["admin"]).post("/api/v1/holidays/", {"date": D(2).isoformat(), "name": "Fest"}, format="json")
    login_as(world["mgr_a"]).post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(2).isoformat(),
                                                             "minutes": 480, "leave_type": "annual"}, format="json")
    c = login_as(world["a1"])
    s = open_sheet(c)["summary"]
    assert s["credited_minutes"] == 480        # not 960


def test_stale_revision_409_and_revision_bump(world, work):
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    r1 = put(c, sheet, [entry(0, work["ta"], 60)])
    assert r1.status_code == 200 and r1.data["revision"] == sheet["revision"] + 1
    r2 = put(c, sheet, [entry(0, work["ta"], 120)])          # stale
    assert r2.status_code == 409 and r2.data["code"] == "stale_revision"
    assert open_sheet(c)["entries"][0]["minutes"] == 60


def test_T17_non_editable_status_rejected(world, work):
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    Timesheet.objects.filter(pk=sheet["id"]).update(status="locked")
    r = put(c, sheet, [entry(0, work["ta"], 60)])
    assert r.status_code == 409 and r.data["code"] == "not_editable"


def test_entry_validation(world, work):
    c = login_as(world["a1"])
    sheet = open_sheet(c)
    bad = [
        [entry(0, work["ta"], 60), entry(0, work["ta"], 30)],                                  # duplicate
        [{"work_date": D(7).isoformat(), "task_id": str(work["ta"].id), "minutes": 60}],        # outside week
        [entry(0, work["ta"], 1000), entry(0, work["tb"], 1000)],                              # >24h
        [{"work_date": D(0).isoformat(), "minutes": 60}],                                       # no task/activity
        [{"work_date": D(0).isoformat(), "task_id": str(uuid.uuid4()), "minutes": 60}],         # unknown task
    ]
    for es in bad:
        r = put(c, sheet, es)
        assert r.status_code == 400, es
    assert open_sheet(c)["entries"] == []                       # nothing partially written


def test_task_eligibility_requires_allocation(world, work):
    from apps.projects.models import Project
    other = Project.objects.create(organisation=world["org"], code="PRJ2", name="Other", owner=world["admin"])
    t = Task.objects.create(project=other, name="Unassigned", created_by=world["admin"])
    c = login_as(world["a1"])
    assert put(c, open_sheet(c), [entry(0, t, 60)]).status_code == 400


def test_cannot_edit_or_read_others_sheet(world, work):
    b = login_as(world["b1"])
    sb = open_sheet(b)
    a = login_as(world["a1"])
    assert a.get(f"/api/v1/timesheets/{sb['id']}/").status_code == 404
    assert put(a, sb, [entry(0, work["ta"], 60)]).status_code == 404
    # team-A manager cannot see team-B sheet; own manager can read but not edit
    assert login_as(world["mgr_a"]).get(f"/api/v1/timesheets/{sb['id']}/").status_code == 404
    mb = login_as(world["mgr_b"])
    assert mb.get(f"/api/v1/timesheets/{sb['id']}/").status_code == 200
    assert put(mb, sb, [entry(0, work["ta"], 60)]).status_code == 403


def test_adhoc_task_flow_and_privacy(world, work):
    c = login_as(world["a1"])
    r = c.post("/api/v1/tasks/adhoc/", {"project_id": str(work["proj"].id), "name": "Fix build"}, format="json")
    assert r.status_code == 201
    again = c.post("/api/v1/tasks/adhoc/", {"project_id": str(work["proj"].id), "name": "fix build"}, format="json")
    assert again.data["id"] == r.data["id"]                                   # reused, no duplicate
    sheet = open_sheet(c)
    t = Task.objects.get(pk=r.data["id"])
    assert put(c, sheet, [entry(0, t, 60)]).status_code == 200
    # other employee cannot book to my ad hoc task nor see it
    b = login_as(world["b1"])
    assert put(b, open_sheet(b), [entry(0, t, 60)]).status_code == 400
    names = [x["name"] for x in b.get(f"/api/v1/projects/{work['proj'].id}/tasks/").data]
    assert "Fix build" not in names
    # unallocated project is refused
    from apps.projects.models import Project
    p2 = Project.objects.create(organisation=world["org"], code="P9", name="x", owner=world["admin"])
    assert c.post("/api/v1/tasks/adhoc/", {"project_id": str(p2.id), "name": "nope"}, format="json").status_code == 400


def test_week_must_be_monday_and_after_joining(world, work):
    c = login_as(world["a1"])
    assert c.post("/api/v1/timesheets/", {"week_start": "2026-12-01"}, format="json").status_code == 400
    assert c.post("/api/v1/timesheets/", {"week_start": "2023-01-02"}, format="json").status_code == 400


def test_allocation_scoping_T01_style(world, work):
    from apps.projects.models import Project
    p = Project.objects.create(organisation=world["org"], code="P3", name="P3", owner=world["admin"])
    ma = login_as(world["mgr_a"])
    body = lambda emp, **kw: {"employee_id": str(emp.id), "project_id": str(p.id), "start": "2026-12-01", "percent": "50", "override_reason": "test", **kw}
    assert ma.post("/api/v1/allocations/", body(world["a1"]), format="json", **H()).status_code == 201
    assert ma.post("/api/v1/allocations/", body(world["b1"]), format="json", **H()).status_code == 404   # other team
    assert login_as(world["a1"]).post("/api/v1/allocations/", body(world["a1"]), format="json", **H()).status_code == 403


def test_allocation_capacity_override_and_sweep(world, work):
    from apps.projects.models import Project
    p = Project.objects.create(organisation=world["org"], code="P4", name="P4", owner=world["admin"])
    ma = login_as(world["mgr_a"])
    b = {"employee_id": str(world["a1"].id), "project_id": str(p.id), "start": "2026-12-01", "percent": "30"}
    r = ma.post("/api/v1/allocations/", b, format="json", **H())            # existing 100% + 30% > 100
    assert r.status_code == 400 and r.data["code"] == "capacity_exceeded"
    r = ma.post("/api/v1/allocations/", {**b, "override_reason": "Release crunch"}, format="json", **H())
    assert r.status_code == 201 and r.data["override_reason"] == "Release crunch"


def test_allocation_end_cannot_rewrite_past(world, work):
    a = Allocation.objects.get(employee=world["a1"])
    ma = login_as(world["mgr_a"])
    r = ma.post(f"/api/v1/allocations/{a.id}/end/", {"end": "2025-01-01"}, format="json")
    assert r.status_code == 400
    future = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
    assert ma.post(f"/api/v1/allocations/{a.id}/end/", {"end": future}, format="json").status_code == 200
    assert login_as(world["mgr_b"]).post(f"/api/v1/allocations/{a.id}/end/", {"end": future}, format="json").status_code == 404


def test_acceptance_75_percent_of_40h_is_30h(world, work):
    from psycopg.types.range import Range
    from apps.projects.models import Project
    p = Project.objects.create(organisation=world["org"], code="P5", name="P5", owner=world["admin"])
    a = Allocation.objects.create(employee=world["a1"], project=p, effective=Range(datetime.date(2026, 1, 1), None, "[)"),
                                  percent=75, approver=world["admin"])
    assert planned_minutes(a, world["a1"], MONDAY) == 1800


def test_T13_midweek_allocation_change(world, work):
    from psycopg.types.range import Range
    from apps.projects.models import Project
    p = Project.objects.create(organisation=world["org"], code="P6", name="P6", owner=world["admin"])
    # starts Wednesday: 3 days of 8h at 50% = 12h
    a = Allocation.objects.create(employee=world["a1"], project=p, effective=Range(D(2), None, "[)"), percent=50, approver=world["admin"])
    assert planned_minutes(a, world["a1"], MONDAY) == 720
    p2 = Project.objects.create(organisation=world["org"], code="P7", name="P7", owner=world["admin"])
    m = Allocation.objects.create(employee=world["a1"], project=p2, effective=Range(D(14), None, "[)"), weekly_minutes=1200,
                                  approver=world["admin"])
    assert planned_minutes(m, world["a1"], MONDAY + datetime.timedelta(days=14)) == 1200


def test_project_visibility_and_creation_rights(world, work):
    assert login_as(world["a1"]).post("/api/v1/projects/", {"code": "N", "name": "n"}, format="json", **H()).status_code == 403
    r = login_as(world["mgr_a"]).post("/api/v1/projects/", {"code": "MP", "name": "n", "owner_id": str(world["admin"].id)},
                                      format="json", **H())
    assert r.status_code == 201 and r.json()["owner_id"] == str(world["mgr_a"].id)     # managers own what they create
    r = login_as(world["admin"]).post("/api/v1/projects/", {"code": "n2", "name": "n", "owner_id": str(world["admin"].id)},
                                      format="json", **H())
    assert r.status_code == 201
    dup = login_as(world["admin"]).post("/api/v1/projects/", {"code": "N2", "name": "n", "owner_id": str(world["admin"].id)},
                                        format="json", **H())
    assert dup.status_code == 409                                              # case-insensitive unique
    codes = [p["code"] for p in login_as(world["a1"]).get("/api/v1/projects/").data["results"]]
    assert codes == ["PRJ1"]                                                    # not the unrelated new project


def test_leave_cannot_be_self_approved(world, work):
    r = login_as(world["a1"]).post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(0).isoformat(),
                                                              "minutes": 480, "leave_type": "x"}, format="json")
    assert r.status_code == 403
    r = login_as(world["mgr_b"]).post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(0).isoformat(),
                                                                 "minutes": 480, "leave_type": "x"}, format="json")
    assert r.status_code == 404


def test_grid_save_audited_and_chain_ok(world, work):
    c = login_as(world["a1"])
    put(c, open_sheet(c), [entry(0, work["ta"], 60)])
    assert audit.verify_chain() is None
