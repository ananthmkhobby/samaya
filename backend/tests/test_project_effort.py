import datetime

from apps.projects.models import Project, Task
from apps.timesheets.models import Timesheet, TimeEntry

from .conftest import login_as, make_employee

WEEK = datetime.date.today() - datetime.timedelta(days=datetime.date.today().weekday()) - datetime.timedelta(weeks=1)


def _setup(world):
    org, unit = world["org"], world["eng"]
    pm = make_employee(org, unit, "P1", "pm@x.com", manager=world["mgr_a"], role="project_manager")
    other_pm = make_employee(org, unit, "P2", "pm2@x.com", manager=world["mgr_a"], role="project_manager")
    mine = Project.objects.create(organisation=org, code="PX", name="Mine", owner=pm, budget_minutes=1000)
    theirs = Project.objects.create(organisation=org, code="PY", name="Theirs", owner=other_pm)
    t_mine = Task.objects.create(project=mine, name="Build", created_by=pm)
    t_theirs = Task.objects.create(project=theirs, name="Secret", created_by=other_pm)
    for emp, status, task, mins in ((world["a1"], "approved", t_mine, 300), (world["a1"], "approved", t_theirs, 120),
                                    (world["b1"], "submitted", t_mine, 200), (pm, "draft", t_mine, 999)):
        sheet, _ = Timesheet.objects.get_or_create(employee=emp, week_start=WEEK, defaults={"status": status, "revision": 3})
        TimeEntry.objects.create(timesheet=sheet, work_date=WEEK, task=task, minutes=mins)
    return pm, other_pm, mine, theirs


def _q(project, basis="approved"):
    return f"?project_id={project.id}&from={WEEK}&to={WEEK + datetime.timedelta(days=6)}&basis={basis}"


def test_owner_sees_only_hours_on_own_project(world):
    pm, other_pm, mine, theirs = _setup(world)
    c = login_as(pm)
    r = c.get("/api/v1/reports/project-effort/" + _q(mine))
    assert r.status_code == 200
    d = r.json()
    assert d["total_minutes"] == 300 and d["people"] == 1                    # approved only; the 120 on another project is invisible
    assert [x["task__name"] for x in d["by_task"]] == ["Build"]
    assert d["budget_used"] == 0.3
    d2 = c.get("/api/v1/reports/project-effort/" + _q(mine, "submitted")).json()
    assert d2["total_minutes"] == 500 and d2["awaiting_approval_minutes"] == 200   # drafts (999) never appear
    assert [p["code"] for p in c.get("/api/v1/reports/my-projects/").json()["results"]] == ["PX"]


def test_other_projects_look_nonexistent_and_drafts_cannot_be_requested(world):
    pm, other_pm, mine, theirs = _setup(world)
    c = login_as(pm)
    assert c.get("/api/v1/reports/project-effort/" + _q(theirs)).status_code == 404
    assert c.get("/api/v1/reports/project-effort/" + _q(mine, "draft")).status_code == 400
    assert c.get("/api/v1/reports/project-effort/?project_id=nope&from=2026-01-01&to=2026-01-31").status_code == 404
    emp = login_as(world["a1"])                                             # a plain employee owns nothing
    assert emp.get("/api/v1/reports/my-projects/").json()["results"] == []
    assert emp.get("/api/v1/reports/project-effort/" + _q(mine)).status_code == 404


def test_admin_and_finance_can_review_any_project(world):
    pm, other_pm, mine, theirs = _setup(world)
    fin = make_employee(world["org"], world["eng"], "F1", "fin@x.com", manager=world["admin"], role="finance")
    for who in (world["admin"], fin):
        c = login_as(who)
        assert c.get("/api/v1/reports/project-effort/" + _q(theirs)).status_code == 200
        assert len(c.get("/api/v1/reports/my-projects/").json()["results"]) == 2
