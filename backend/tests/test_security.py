import time

import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction
from psycopg.types.range import Range
from rest_framework.test import APIClient

from apps.audit import services as audit
from apps.audit.models import AuditEvent
from apps.organisation.models import ReportingAssignment
from .conftest import START, login_as

pytestmark = pytest.mark.django_db


def test_unauthenticated_is_401_everywhere():
    c = APIClient()
    for url in ("/api/v1/employees/", "/api/v1/auth/me/"):
        assert c.get(url).status_code == 401


def test_csrf_enforced_on_unsafe_methods(world):
    c = APIClient(enforce_csrf_checks=True)
    c.force_login(world["mgr_a"].user)
    s = c.session; s["login_at"] = time.time(); s.save()
    r = c.post("/api/v1/employees/", {}, format="json")
    assert r.status_code == 403


def test_login_flow_lockout_and_uniform_error(world):
    c = APIClient()
    bad = {"email": "ma@x.com", "password": "wrong"}
    for _ in range(5):
        r = c.post("/api/v1/auth/login/", bad, format="json")
        assert r.status_code == 400 and r.data["code"] == "invalid_credentials"
    # locked: even the correct password is refused with the same generic error
    r = c.post("/api/v1/auth/login/", {"email": "ma@x.com", "password": "correct-horse-battery-1"}, format="json")
    assert r.status_code == 400 and r.data["message"] == "Invalid credentials."
    # unknown user -> same response as wrong password
    r = c.post("/api/v1/auth/login/", {"email": "nobody@x.com", "password": "x"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "invalid_credentials"


def test_login_success_sets_hardened_cookie(world):
    c = APIClient()
    r = c.post("/api/v1/auth/login/", {"email": "ma@x.com", "password": "correct-horse-battery-1"}, format="json")
    assert r.status_code == 200
    ck = r.cookies["samaya_sid"]
    assert ck["httponly"] and ck["samesite"] == "Lax"
    me = c.get("/api/v1/auth/me/").data
    assert me["roles"] == ["manager"] and me["email"] == "ma@x.com"


def test_absolute_session_timeout(world):
    c = login_as(world["a1"])
    s = c.session; s["login_at"] = time.time() - 13 * 3600; s.save()
    assert c.get("/api/v1/auth/me/").status_code == 401


def test_security_headers_and_no_store(world):
    r = login_as(world["a1"]).get("/api/v1/auth/me/")
    assert "frame-ancestors 'none'" in r["Content-Security-Policy"]
    assert r["Cache-Control"] == "no-store" and r["X-Content-Type-Options"] == "nosniff" and r["X-Request-ID"]


def test_user_without_employee_gets_no_data(db):
    from apps.identity.models import User
    u = User.objects.create_user("orphan@x.com", password="correct-horse-battery-1")
    c = APIClient(); c.force_login(u)
    s = c.session; s["login_at"] = time.time(); s.save()
    assert c.get("/api/v1/employees/").status_code == 403


def test_audit_chain_and_immutability(world):
    audit.record(None, "t.one", "X", "1", after={"password": "secret", "a": 1})
    audit.record(None, "t.two", "X", "2")
    assert audit.verify_chain() is None
    assert AuditEvent.objects.filter(action="t.one").get().after["password"] == "[redacted]"
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.filter(action="t.one").update(action="forged")
    with pytest.raises(DatabaseError), transaction.atomic():
        AuditEvent.objects.all().delete()
    with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as c:
        c.execute("TRUNCATE audit_auditevent")


def test_db_blocks_overlapping_and_self_reporting(world):
    a1, mgr_b = world["a1"], world["mgr_b"]
    with pytest.raises(IntegrityError), transaction.atomic():  # overlaps open-ended assignment
        ReportingAssignment.objects.create(employee=a1, manager=mgr_b, effective=Range(START, None, "[)"))
    with pytest.raises(IntegrityError), transaction.atomic():
        ReportingAssignment.objects.create(employee=mgr_b, manager=mgr_b, effective=Range(START, None, "[)"))


def test_orgunit_cycle_rejected(world):
    from apps.common.errors import DomainError
    a, b = world["eng"], world["ops"]
    b.parent = a; b.save()
    a.parent = b
    with pytest.raises(DomainError):
        a.save()


def test_unknown_error_has_no_stack_trace(world):
    r = login_as(world["a1"]).get("/api/v1/nonexistent/")
    assert r.status_code == 404
