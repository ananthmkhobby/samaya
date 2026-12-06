import datetime
import re
import uuid

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.identity.models import RoleGrant
from .conftest import login_as

pytestmark = pytest.mark.django_db
H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}


def test_policy_admin_only_and_bumps_version(world):
    assert login_as(world["a1"]).patch("/api/v1/organisation/", {"shortage_policy": "block"}, format="json").status_code == 403
    r = login_as(world["admin"]).patch("/api/v1/organisation/", {"shortage_policy": "block", "daily_limit_minutes": 600}, format="json")
    assert r.status_code == 200 and r.data["shortage_policy"] == "block" and r.data["policy_version"] == 2
    assert AuditEvent.objects.filter(action="organisation.policy_update").exists()
    assert login_as(world["admin"]).patch("/api/v1/organisation/", {"timezone": "Mars/Base"}, format="json").status_code == 400


def test_org_units_create_archive_and_duplicate(world):
    a = login_as(world["admin"])
    r = a.post("/api/v1/org-units/", {"name": "Design", "parent_id": str(world["eng"].id)}, format="json")
    assert r.status_code == 201
    assert a.post("/api/v1/org-units/", {"name": "design", "parent_id": str(world["eng"].id)}, format="json").status_code == 409
    assert login_as(world["mgr_a"]).post("/api/v1/org-units/", {"name": "X1"}, format="json").status_code == 403
    assert a.post(f"/api/v1/org-units/{world['eng'].id}/archive/").status_code == 409     # has active child
    assert a.post(f"/api/v1/org-units/{r.data['id']}/archive/").status_code == 200


def test_roles_grant_revoke_guards(world):
    a = login_as(world["admin"])
    r = a.post("/api/v1/admin-api/roles/", {"employee_id": str(world["a1"].id), "role": "finance"}, format="json")
    assert r.status_code == 201
    assert "finance" in login_as(world["a1"]).get("/api/v1/auth/me/").data["roles"]
    assert a.post("/api/v1/admin-api/roles/", {"employee_id": str(world["a1"].id), "role": "finance"}, format="json").status_code == 409
    assert a.post("/api/v1/admin-api/roles/", {"employee_id": str(world["a1"].id), "role": "root"}, format="json").status_code == 400
    assert login_as(world["mgr_a"]).post("/api/v1/admin-api/roles/", {"employee_id": str(world["a1"].id), "role": "admin"}, format="json").status_code == 403
    assert a.post(f"/api/v1/admin-api/roles/{r.data['id']}/revoke/").status_code == 204
    assert "finance" not in login_as(world["a1"]).get("/api/v1/auth/me/").data["roles"]
    admin_grant = RoleGrant.objects.get(user=world["admin"].user, role="admin")
    assert a.post(f"/api/v1/admin-api/roles/{admin_grant.id}/revoke/").status_code == 409   # self / last admin


def test_invite_and_set_password_flow_single_use(world, settings):
    settings.DEBUG = True
    a = login_as(world["admin"])
    r = a.post(f"/api/v1/employees/{world['a1'].id}/invite/")
    assert r.status_code == 200 and len(mail.outbox) == 1
    m = re.search(r"uid=([^&]+)&token=(\S+)", mail.outbox[0].body)
    c = APIClient()
    body = {"uid": m.group(1), "token": m.group(2), "password": "A-very-long-pass-2026!"}
    assert c.post("/api/v1/auth/set-password/", {**body, "password": "short"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/set-password/", body, format="json").status_code == 200
    assert c.post("/api/v1/auth/set-password/", body, format="json").status_code == 400          # token is single use
    assert c.post("/api/v1/auth/login/", {"email": "e1@x.com", "password": body["password"]}, format="json").status_code == 200
    # manager can invite own report but not another team's
    assert login_as(world["mgr_a"]).post(f"/api/v1/employees/{world['b1'].id}/invite/").status_code == 404


def test_forgot_password_does_not_reveal_accounts(world):
    c = APIClient()
    ok = c.post("/api/v1/auth/forgot/", {"email": "e1@x.com"}, format="json")
    nope = c.post("/api/v1/auth/forgot/", {"email": "ghost@x.com"}, format="json")
    assert ok.status_code == nope.status_code == 200 and ok.data == nope.data
    assert len(mail.outbox) == 1


def test_change_password_requires_current(world):
    c = login_as(world["a1"])
    assert c.post("/api/v1/auth/change-password/", {"current": "wrong", "password": "Another-long-pass-77"}, format="json").status_code == 400
    assert c.post("/api/v1/auth/change-password/", {"current": "correct-horse-battery-1", "password": "Another-long-pass-77"}, format="json").status_code == 200
    assert APIClient().post("/api/v1/auth/login/", {"email": "e1@x.com", "password": "Another-long-pass-77"}, format="json").status_code == 200


def test_project_edit_owner_or_admin_only(world, work):
    p = work["proj"]
    assert login_as(world["a1"]).patch(f"/api/v1/projects/{p.id}/", {"name": "Hack"}, format="json").status_code == 404
    a = login_as(world["admin"])
    r = a.patch(f"/api/v1/projects/{p.id}/", {"name": "Renamed", "status": "archived"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "archived"
    assert a.patch(f"/api/v1/projects/{p.id}/", {"code": "NEW"}, format="json").status_code == 403    # code immutable


def test_holiday_delete_leave_list_and_cancel(world):
    a = login_as(world["admin"])
    h = a.post("/api/v1/holidays/", {"date": "2026-12-25", "name": "Xmas"}, format="json")
    assert h.status_code == 201
    assert login_as(world["a1"]).delete(f"/api/v1/holidays/{h.data['id']}/").status_code == 403
    assert a.delete(f"/api/v1/holidays/{h.data['id']}/").status_code == 204
    ma = login_as(world["mgr_a"])
    lr = ma.post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": "2026-12-09", "minutes": 480, "leave_type": "annual"}, format="json")
    assert lr.status_code == 201
    assert [x["id"] for x in ma.get("/api/v1/leave-records/").data] == [lr.data["id"]]
    assert login_as(world["mgr_b"]).post(f"/api/v1/leave-records/{lr.data['id']}/cancel/").status_code == 404
    assert ma.post(f"/api/v1/leave-records/{lr.data['id']}/cancel/").status_code == 204
    assert ma.get("/api/v1/leave-records/").data == []
    assert login_as(world["a1"]).get("/api/v1/leave-records/").status_code == 403


def test_delegations_list_scoped(world):
    ma = login_as(world["mgr_a"])
    start = datetime.date.today().isoformat()
    end = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
    assert ma.post("/api/v1/delegations/", {"delegate_id": str(world["admin"].id), "start": start, "end": end}, format="json").status_code == 201
    assert len(ma.get("/api/v1/delegations/").data) == 1
    assert login_as(world["mgr_b"]).get("/api/v1/delegations/").data == []


def test_bootstrap_org_creates_admin_and_activities(db, settings):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    from apps.organisation.models import Organisation
    from apps.projects.models import ActivityType
    call_command("bootstrap_org", org_name="Zed", org_code="ZED", admin_email="Boss@Zed.com", admin_name="Boss", stdout=__import__("io").StringIO())
    org = Organisation.objects.get(code="ZED")
    assert ActivityType.objects.filter(organisation=org).count() == 8 and ActivityType.objects.get(organisation=org, code="LEAVE").time_off
    u = RoleGrant.objects.get(role="admin").user
    assert u.email == "boss@zed.com" and not u.has_usable_password()
    assert len(mail.outbox) == 1 and "set-password?uid=" in mail.outbox[0].body
    with pytest.raises(CommandError):
        call_command("bootstrap_org", org_name="Zed", org_code="ZED", admin_email="x@zed.com", admin_name="X")
    me = login_as(__import__("apps.organisation.models", fromlist=["Employee"]).Employee.objects.get(user=u))
    assert me.get("/api/v1/auth/me/").data["roles"] == ["admin"]


def test_seed_review_creates_roles_and_can_be_deactivated(world):
    from io import StringIO

    from django.core.management import call_command

    from apps.identity.models import User
    from apps.organisation.models import Organisation
    Organisation.objects.exclude(pk=world["org"].pk).delete()
    out = StringIO()
    call_command("seed_review", stdout=out)
    text = out.getvalue()
    for loc in ("admin", "manager", "pm", "member"):
        assert f"review.{loc}@review.example" in text
    u = User.objects.get(email="review.pm@review.example")
    pw = [ln for ln in text.splitlines() if "review.pm@" in ln][0].split()[-1]
    assert len(pw) >= 16 and u.check_password(pw)
    c = login_as(world["admin"])  # org still consistent; PM owns the sample project
    assert c.get("/api/v1/employees/").status_code == 200
    call_command("seed_review", stdout=StringIO())  # idempotent: no second org/users
    assert User.objects.filter(email__endswith="@review.example").count() == 4
    call_command("seed_review", "--deactivate", stdout=StringIO())
    assert not User.objects.filter(email__endswith="@review.example", is_active=True).exists()


def test_seed_review_accepts_a_chosen_password_but_enforces_the_policy(world):
    from io import StringIO

    from django.core.exceptions import ValidationError
    from django.core.management import call_command

    from apps.identity.models import User
    from apps.organisation.models import Organisation
    Organisation.objects.exclude(pk=world["org"].pk).delete()
    try:
        call_command("seed_review", "--password", "short", stdout=StringIO())
        raise AssertionError("weak password must be refused")
    except ValidationError:
        pass
    call_command("seed_review", "--password", "Review-Panel-Visit-2026", stdout=StringIO())
    assert User.objects.get(email="review.member@review.example").check_password("Review-Panel-Visit-2026")
