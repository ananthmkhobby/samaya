"""Synthetic demo data for LOCAL use only. Refuses to run unless DEBUG is on (never in production)."""
import datetime
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from psycopg.types.range import Range

from apps.allocations.models import Allocation
from apps.approvals.models import TimesheetRevision
from apps.identity.models import RoleGrant, User
from apps.organisation.models import Employee, EmploymentHistory, Organisation, OrgUnit, ReportingAssignment
from apps.projects.models import Project, Task
from apps.timesheets.models import Timesheet, TimeEntry
from apps.workcal.models import Holiday

DEMO_PASSWORD = "Samaya-Demo-2026!"          # demo data only
DEPTS = ["Engineering", "Operations", "Finance", "Design", "Support"]


class Command(BaseCommand):
    help = "Create synthetic demo data (local only)."

    def add_arguments(self, p):
        p.add_argument("--employees", type=int, default=40)
        p.add_argument("--weeks", type=int, default=4)

    @transaction.atomic
    def handle(self, *a, employees, weeks, **kw):
        if not settings.DEBUG or settings.SETTINGS_MODULE.endswith("prod"):
            raise CommandError("seed_demo refuses to run unless DJANGO_DEBUG=1 on a non-production settings module.")
        if Organisation.objects.exists():
            raise CommandError("Data already exists; seed_demo only runs on an empty database.")
        rnd = random.Random(7)
        org = Organisation.objects.create(name="Demo Co", code="DEMO")
        units = [OrgUnit.objects.create(organisation=org, name=n) for n in DEPTS]
        start = datetime.date(2024, 1, 1)
        today = timezone.localdate()
        monday = today - datetime.timedelta(days=today.weekday())

        def mk(i, role=None):
            return User(email=f"user{i:04d}@demo.example", is_active=True)
        n_mgr = max(2, employees // 12)
        users = [mk(i) for i in range(employees + 1)]
        for u in users:
            u.set_unusable_password()
        User.objects.bulk_create(users)
        users = list(User.objects.order_by("email"))
        emps = Employee.objects.bulk_create([
            Employee(organisation=org, user=u, number=f"D{i:04d}", email=u.email, name=f"Demo Person {i}", joining_date=start,
                     employment_type="full_time") for i, u in enumerate(users)])
        admin, managers, staff = emps[0], emps[1:1 + n_mgr], emps[1 + n_mgr:]
        EmploymentHistory.objects.bulk_create([EmploymentHistory(employee=e, org_unit=units[i % len(units)], designation="Engineer",
                                                                  effective=Range(start, None, "[)")) for i, e in enumerate(emps)])
        lines = [ReportingAssignment(employee=m, manager=admin, effective=Range(start, None, "[)")) for m in managers]
        lines += [ReportingAssignment(employee=e, manager=managers[i % n_mgr], effective=Range(start, None, "[)")) for i, e in enumerate(staff)]
        ReportingAssignment.objects.bulk_create(lines)
        RoleGrant.objects.bulk_create([RoleGrant(user=admin.user, role="admin", effective_from=start)] +
                                      [RoleGrant(user=m.user, role="manager", effective_from=start) for m in managers])
        projects = Project.objects.bulk_create([Project(organisation=org, code=f"P{i:02d}", name=f"Project {i}", owner=admin) for i in range(max(4, employees // 10))])
        tasks = Task.objects.bulk_create([Task(project=p, name=f"{p.code} Task {j}", created_by=admin) for p in projects for j in range(4)])
        from apps.organisation.services import ensure_default_activities
        ensure_default_activities(org)
        Holiday.objects.create(organisation=org, date=monday - datetime.timedelta(days=7 * weeks) + datetime.timedelta(days=2), name="Demo holiday")
        allocs = [Allocation(employee=e, project=projects[i % len(projects)], effective=Range(start, None, "[)"), percent=100, approver=admin)
                  for i, e in enumerate(emps[1:], 1)]
        Allocation.objects.bulk_create(allocs)
        by_proj = {}
        for t in tasks:
            by_proj.setdefault(t.project_id, []).append(t)
        sheets, entries = [], []
        for w in range(1, weeks + 1):
            ws = monday - datetime.timedelta(weeks=w)
            for e in emps[1:]:
                status = "approved" if rnd.random() < 0.8 else "submitted"
                sheets.append(Timesheet(employee=e, week_start=ws, status=status, revision=3))
        Timesheet.objects.bulk_create(sheets)
        for s in Timesheet.objects.filter(week_start__lt=monday).select_related("employee"):
            i = int(s.employee.number[1:])
            ts = by_proj[projects[i % len(projects)].id]
            for d in range(5):
                entries.append(TimeEntry(timesheet=s, work_date=s.week_start + datetime.timedelta(days=d), task=ts[d % len(ts)], minutes=480))
        TimeEntry.objects.bulk_create(entries, batch_size=2000)
        TimesheetRevision.objects.bulk_create([TimesheetRevision(timesheet=s, revision=3, kind="approved", snapshot={"seeded": True})
                                               for s in Timesheet.objects.filter(status="approved")], batch_size=2000)
        # Named, role-based demo accounts with ONE documented demo password (local/UAT data only; command refuses in prod).
        named = [(admin, "admin@samaya.demo", "Asha Admin", None),
                 (managers[0], "manager@samaya.demo", "Manoj Manager", None),
                 (managers[1], "manager2@samaya.demo", "Meera Manager", None),
                 (staff[1], "pm@samaya.demo", "Priya ProjectManager", "project_manager"),
                 (staff[2], "finance@samaya.demo", "Farid Finance", "finance"),
                 (staff[0], "employee@samaya.demo", "Esha Employee", None),
                 (staff[3], "employee2@samaya.demo", "Eli Employee", None)]
        for e, email, name, role in named:
            e.email, e.name = email, name
            e.save(update_fields=["email", "name"])
            e.user.email = email
            e.user.set_password(DEMO_PASSWORD)
            e.user.save(update_fields=["email", "password"])
            if role:
                RoleGrant.objects.create(user=e.user, role=role, effective_from=start)
        projects[1].owner = staff[1]
        projects[1].save(update_fields=["owner"])
        self.stdout.write(f"Seeded {len(emps)} employees, {len(projects)} projects, {len(sheets)} sheets.")
        self.stdout.write("Demo accounts (password for all: %s):" % DEMO_PASSWORD)
        for _e, email, name, role in named:
            self.stdout.write(f"  {email:26} {name:22} {role or ('admin' if email.startswith('admin') else 'manager' if email.startswith('manager') else 'employee')}")
