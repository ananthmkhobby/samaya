import datetime
import time

import pytest
from psycopg.types.range import Range
from rest_framework.test import APIClient

from apps.identity.models import RoleGrant, User
from apps.organisation.models import Employee, EmploymentHistory, Organisation, OrgUnit, ReportingAssignment

TODAY = datetime.date.today()
START = datetime.date(2024, 1, 1)


def make_employee(org, unit, number, email, manager=None, role=None, name=None):
    user = User.objects.create_user(email, password="correct-horse-battery-1")
    emp = Employee.objects.create(organisation=org, user=user, number=number, email=email, name=name or number,
                                  joining_date=START, employment_type="full_time")
    EmploymentHistory.objects.create(employee=emp, org_unit=unit, designation="Engineer", effective=Range(START, None, "[)"))
    if manager:
        ReportingAssignment.objects.create(employee=emp, manager=manager, effective=Range(START, None, "[)"))
    if role:
        RoleGrant.objects.create(user=user, role=role, effective_from=START)
    return emp


def login_as(emp):
    c = APIClient()
    c.force_login(emp.user)
    s = c.session
    s["login_at"] = time.time()
    s.save()
    return c


@pytest.fixture
def world(db):
    org = Organisation.objects.create(name="Acme", code="ACME")
    eng = OrgUnit.objects.create(organisation=org, name="Engineering")
    ops = OrgUnit.objects.create(organisation=org, name="Operations")
    admin = make_employee(org, eng, "A1", "admin@x.com", role="admin")
    mgr_a = make_employee(org, eng, "M1", "ma@x.com", manager=admin, role="manager")
    mgr_b = make_employee(org, ops, "M2", "mb@x.com", manager=admin, role="manager")
    a1 = make_employee(org, eng, "E1", "e1@x.com", manager=mgr_a)
    b1 = make_employee(org, ops, "E2", "e2@x.com", manager=mgr_b)
    return dict(org=org, eng=eng, ops=ops, admin=admin, mgr_a=mgr_a, mgr_b=mgr_b, a1=a1, b1=b1)


NEW = {"number": "E99", "email": "new@x.com", "name": "New Hire", "joining_date": "2026-12-01",
       "employment_type": "full_time", "designation": "Analyst"}


@pytest.fixture(autouse=True)
def _clear_cache():
    from django.core.cache import cache
    cache.clear()


MONDAY = datetime.date(2026, 11, 30)   # week of 30 Nov – 4 Dec 2026


@pytest.fixture
def work(world):
    """Project with tasks, allocations for a1 (team A) and b1 (team B)."""
    from apps.allocations.models import Allocation
    from apps.projects.models import ActivityType, Project, Task
    org, admin = world["org"], world["admin"]
    proj = Project.objects.create(organisation=org, code="PRJ1", name="Project One", owner=admin)
    ta = Task.objects.create(project=proj, name="Task A", created_by=admin)
    tb = Task.objects.create(project=proj, name="Task B", created_by=admin)
    leave = ActivityType.objects.create(organisation=org, code="LEAVE", name="Leave", productive=False, time_off=True)
    for emp in (world["a1"], world["b1"]):
        Allocation.objects.create(employee=emp, project=proj, effective=Range(datetime.date(2026, 1, 1), None, "[)"),
                                  percent=100, approver=admin)
    return dict(proj=proj, ta=ta, tb=tb, leave=leave)
