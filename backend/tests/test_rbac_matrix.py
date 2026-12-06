"""Role x endpoint authorisation matrix (REQUIREMENTS §2, §12: all permissions enforced server-side).
Rows: request. Columns: expected HTTP status for admin / manager / project_manager / finance / employee."""
import datetime
import uuid

import pytest

from .conftest import MONDAY, login_as, make_employee

pytestmark = pytest.mark.django_db
ROLES = ["admin", "manager", "pm", "finance", "employee"]
WEEK = (MONDAY - datetime.timedelta(days=7)).isoformat()
RANGE = f"from={WEEK}&to={(MONDAY).isoformat()}"


@pytest.fixture
def people(world, work):
    pm = make_employee(world["org"], world["eng"], "P1", "pm@x.com", manager=world["mgr_a"], role="project_manager", name="PM")
    fin = make_employee(world["org"], world["eng"], "F1", "fin@x.com", manager=world["mgr_a"], role="finance", name="Fin")
    return {"admin": world["admin"], "manager": world["mgr_a"], "pm": pm, "finance": fin, "employee": world["a1"]}


def H():
    return {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}


# (method, path-builder, body-builder, [admin, manager, pm, finance, employee])
CASES = [
    ("GET", "/api/v1/employees/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/org-units/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/notifications/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/approvals/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/delegations/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/organisation/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/activities/", None, [200, 200, 200, 200, 200]),
    ("GET", "/api/v1/holidays/", None, [200, 200, 200, 200, 200]),
    ("PATCH", "/api/v1/organisation/", {"deadline_weekday": 4}, [200, 403, 403, 403, 403]),
    ("POST", "/api/v1/org-units/", lambda: {"name": "U-" + uuid.uuid4().hex[:6]}, [201, 403, 403, 403, 403]),
    ("GET", "/api/v1/admin-api/roles/", None, [200, 403, 403, 403, 403]),
    ("GET", "/api/v1/audit/", None, [200, 403, 403, 403, 403]),
    ("GET", "/api/v1/audit/verify/", None, [200, 403, 403, 403, 403]),
    ("POST", "/api/v1/holidays/", lambda: {"date": "2027-01-26", "name": "Republic Day " + uuid.uuid4().hex[:4]}, [201, 403, 403, 403, 403]),
    ("POST", "/api/v1/projects/", lambda: {"code": "N" + uuid.uuid4().hex[:6], "name": "New", "owner_id": str(OWNER[0])}, [201, 201, 201, 403, 403]),
    ("POST", f"/api/v1/periods/{WEEK}/lock/", {"reason": "t"}, [200, 403, 403, 403, 403]),
    ("GET", "/api/v1/leave-records/", None, [200, 200, 403, 403, 403]),
    ("GET", f"/api/v1/reports/compliance/?week_start={WEEK}", None, [200, 200, 403, 403, 403]),
    ("GET", f"/api/v1/reports/utilisation/?{RANGE}", None, [200, 200, 403, 200, 403]),
    ("GET", f"/api/v1/reports/effort/?{RANGE}", None, [200, 200, 200, 200, 200]),
    ("GET", f"/api/v1/reports/allocations/?week_start={WEEK}", None, [200, 200, 403, 200, 403]),
    ("POST", "/api/v1/exports/", {"report": "compliance", "params": {"week_start": WEEK}}, [201, 201, 403, 403, 403]),
    ("POST", "/api/v1/reminders/", lambda: {"employee_ids": [str(OWNER[1])], "week_start": WEEK}, [200, 200, 403, 403, 403]),
]
OWNER = [None, None]


@pytest.mark.parametrize("method,path,body,expected", CASES, ids=[f"{c[0]} {c[1].split('?')[0]}" for c in CASES])
def test_role_matrix(method, path, body, expected, people, world):
    OWNER[0], OWNER[1] = world["admin"].id, world["a1"].id
    for role, want in zip(ROLES, expected, strict=True):
        c = login_as(people[role])
        b = body() if callable(body) else body
        extra = H() if method == "POST" else {}
        r = getattr(c, method.lower())(path, b, format="json", **extra) if method != "GET" else c.get(path)
        assert r.status_code == want, f"{role} {method} {path} -> {r.status_code} (want {want}) {getattr(r, 'data', '')}"


def test_unauthenticated_gets_401_everywhere():
    from rest_framework.test import APIClient
    c = APIClient()
    for _, path, _, _ in CASES:
        assert c.get(path.split("?")[0]).status_code in (401, 405), path


def test_finance_cannot_write_anything(people, world, work):
    c = login_as(people["finance"])
    assert c.post("/api/v1/allocations/", {"employee_id": str(world["a1"].id), "project_id": str(work["proj"].id), "start": "2027-01-04", "percent": "10"},
                  format="json", **H()).status_code in (403, 404)   # out-of-scope ids look missing
    assert c.post("/api/v1/employees/", {"number": "Z1", "email": "z@x.com", "name": "Z", "joining_date": "2027-01-01", "employment_type": "full_time",
                                         "designation": "x"}, format="json", **H()).status_code == 403


def test_pm_sees_only_owned_or_allocated_projects(people, world, work):
    from apps.projects.models import Project
    other = Project.objects.create(organisation=world["org"], code="PRJ9", name="Hidden", owner=world["admin"])
    r = login_as(people["pm"]).get("/api/v1/projects/")
    assert other.code not in [p["code"] for p in r.data["results"]]
    assert login_as(people["pm"]).get(f"/api/v1/projects/{other.id}/tasks/").status_code == 404
