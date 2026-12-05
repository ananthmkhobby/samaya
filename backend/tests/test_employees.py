import uuid

import pytest

from apps.audit.models import AuditEvent
from apps.organisation.models import Employee, ReportingAssignment
from .conftest import NEW, login_as

pytestmark = pytest.mark.django_db
H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}


def test_T01_manager_creates_direct_report_without_admin(world):
    c = login_as(world["mgr_a"])
    r = c.post("/api/v1/employees/", NEW, format="json", **H())
    assert r.status_code == 201, r.data
    assert r.data["manager_id"] == str(world["mgr_a"].id)
    assert r.data["org_unit"]["name"] == "Engineering"
    assert AuditEvent.objects.filter(action="employee.create", object_id=r.data["id"]).exists()
    # new report is now visible to that manager only
    assert login_as(world["mgr_a"]).get(f"/api/v1/employees/{r.data['id']}/").status_code == 200
    assert login_as(world["mgr_b"]).get(f"/api/v1/employees/{r.data['id']}/").status_code == 404


def test_manager_cannot_set_other_manager_or_foreign_unit(world):
    c = login_as(world["mgr_a"])
    # manager_id from a manager is ignored: report always lands under the caller
    r = c.post("/api/v1/employees/", {**NEW, "manager_id": str(world["mgr_b"].id)}, format="json", **H())
    assert r.status_code == 201 and r.data["manager_id"] == str(world["mgr_a"].id)
    r = c.post("/api/v1/employees/", {**NEW, "number": "E100", "email": "n2@x.com", "org_unit_id": str(world["ops"].id)},
               format="json", **H())
    assert r.status_code == 403


def test_employee_cannot_create(world):
    r = login_as(world["a1"]).post("/api/v1/employees/", NEW, format="json", **H())
    assert r.status_code == 403


def test_duplicate_employee_number_rejected(world):
    c = login_as(world["mgr_a"])
    r = c.post("/api/v1/employees/", {**NEW, "number": "E1"}, format="json", **H())
    assert r.status_code == 400 and "number" in r.data["field_errors"]
    assert "request_id" in r.data


def test_T02_manager_cannot_read_or_edit_other_teams_employee(world):
    c = login_as(world["mgr_a"])
    other = world["b1"].id
    assert c.get(f"/api/v1/employees/{other}/").status_code == 404
    assert c.patch(f"/api/v1/employees/{other}/", {"name": "x"}, format="json").status_code == 404
    assert c.post(f"/api/v1/employees/{other}/deactivate/").status_code == 404
    ids = {e["id"] for e in c.get("/api/v1/employees/").data["results"]}
    assert str(other) not in ids and str(world["a1"].id) in ids


def test_invalid_uuid_is_404_not_500(world):
    assert login_as(world["mgr_a"]).get("/api/v1/employees/not-a-uuid/").status_code == 404


def test_employee_sees_only_self_and_cannot_edit_protected_fields(world):
    c = login_as(world["a1"])
    assert [e["id"] for e in c.get("/api/v1/employees/").data["results"]] == [str(world["a1"].id)]
    assert c.patch(f"/api/v1/employees/{world['a1'].id}/", {"name": "Hacker"}, format="json").status_code == 403
    assert c.get(f"/api/v1/employees/{world['mgr_a'].id}/").status_code == 404


def test_manager_edit_limits(world):
    c = login_as(world["mgr_a"])
    url = f"/api/v1/employees/{world['a1'].id}/"
    assert c.patch(url, {"weekly_minutes": 1200}, format="json").status_code == 200
    assert c.patch(url, {"manager_id": str(world["mgr_a"].id)}, format="json").status_code == 403  # protected/unknown
    assert c.patch(url, {"number": "ZZ"}, format="json").status_code == 403  # admin-only
    # cannot edit self either (protected profile)
    assert c.patch(f"/api/v1/employees/{world['mgr_a'].id}/", {"name": "n"}, format="json").status_code == 403


def test_deactivate_blocks_login_and_is_audited(world):
    c = login_as(world["mgr_a"])
    emp = world["a1"]
    emp_client = login_as(emp)
    assert emp_client.get("/api/v1/auth/me/").status_code == 200
    assert c.post(f"/api/v1/employees/{emp.id}/deactivate/").status_code == 200
    assert emp_client.get("/api/v1/auth/me/").status_code in (401, 403)  # existing session dies
    assert AuditEvent.objects.filter(action="employee.deactivate").exists()
    assert Employee.objects.get(pk=emp.pk).status == "inactive"  # soft: row retained


def test_idempotent_create_and_key_reuse(world):
    c = login_as(world["mgr_a"])
    h = H()
    r1 = c.post("/api/v1/employees/", NEW, format="json", **h)
    r2 = c.post("/api/v1/employees/", NEW, format="json", **h)
    assert r1.status_code == 201 and r2.status_code == 201 and r1.data == r2.data
    assert Employee.objects.filter(number="E99").count() == 1
    r3 = c.post("/api/v1/employees/", {**NEW, "name": "Different"}, format="json", **h)
    assert r3.status_code == 409
    assert c.post("/api/v1/employees/", NEW, format="json").status_code == 400  # key required


def test_transfer_preserves_history_admin_only(world):
    import datetime
    a1 = world["a1"]
    eff = datetime.date(2026, 6, 1)
    body = {"manager_id": str(world["mgr_b"].id), "effective": eff.isoformat()}
    assert login_as(world["mgr_a"]).post(f"/api/v1/employees/{a1.id}/transfer/", body, format="json").status_code == 403
    r = login_as(world["admin"]).post(f"/api/v1/employees/{a1.id}/transfer/", body, format="json")
    assert r.status_code == 200, r.data
    lines = ReportingAssignment.objects.filter(employee=a1).order_by("effective")
    assert lines.count() == 2
    old, new = lines
    assert old.manager_id == world["mgr_a"].id and old.effective.upper == eff   # history retained (T12)
    assert new.manager_id == world["mgr_b"].id
    # current access follows new line
    assert login_as(world["mgr_b"]).get(f"/api/v1/employees/{a1.id}/").status_code == 200
    assert login_as(world["mgr_a"]).get(f"/api/v1/employees/{a1.id}/").status_code == 404


def test_transfer_cycle_rejected(world):
    # admin -> mgr_a -> a1 ; making admin report to a1 would create a cycle
    r = login_as(world["admin"]).post(f"/api/v1/employees/{world['admin'].id}/transfer/",
                                      {"manager_id": str(world["a1"].id), "effective": "2026-06-01"}, format="json")
    assert r.status_code == 400
