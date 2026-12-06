"""Sample accounts for a stakeholder/director review on a UAT host. Creates four clearly-named accounts (admin, manager,
project manager, team member) with a small sample project, in the EXISTING organisation. Random passwords are printed once to
the operator's terminal; nothing is stored in the repository. `--deactivate` switches the accounts off after the review."""
import datetime

from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import get_random_string
from psycopg.types.range import Range

from apps.allocations.models import Allocation
from apps.identity.models import RoleGrant, User
from apps.organisation.models import Employee, EmploymentHistory, Organisation, OrgUnit, ReportingAssignment
from apps.organisation.services import ensure_default_activities
from apps.projects.models import Project, Task
from apps.timesheets.models import Timesheet, TimeEntry

ACCOUNTS = [  # local part, name, number, role
    ("admin", "Review Admin", "R0001", "admin"),
    ("manager", "Review Manager", "R0002", "manager"),
    ("pm", "Review Project Manager", "R0003", "project_manager"),
    ("member", "Review Team Member", "R0004", None),
]
ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_password():
    return get_random_string(18, ALPHABET) + "-7"


class Command(BaseCommand):
    help = "Create (or deactivate) sample review accounts: admin, manager, project manager, team member."

    def add_arguments(self, p):
        p.add_argument("--domain", default="review.example", help="email domain for the sample logins (not a real mailbox)")
        p.add_argument("--reset", action="store_true", help="issue new passwords for existing review accounts")
        p.add_argument("--password", help="use this one memorable password for every review account instead of random ones "
                                          "(must still pass the password policy: 12+ characters, not common). Review period only.")
        p.add_argument("--deactivate", action="store_true", help="disable all review accounts (end of review)")

    @transaction.atomic
    def handle(self, *a, domain, reset, deactivate, password=None, **kw):
        emails = [f"review.{loc}@{domain}" for loc, *_ in ACCOUNTS]
        if deactivate:
            n = User.objects.filter(email__in=emails).update(is_active=False)
            self.stdout.write(f"Deactivated {n} review account(s).")
            return
        orgs = list(Organisation.objects.all()[:2])
        if len(orgs) != 1:
            raise CommandError("Expected exactly one organisation (run bootstrap_org first).")
        org = orgs[0]
        unit = OrgUnit.objects.filter(organisation=org).order_by("name").first()
        if unit is None:
            raise CommandError("The organisation has no department.")
        start = timezone.localdate() - datetime.timedelta(days=30)
        today = timezone.localdate()
        monday = today - datetime.timedelta(days=today.weekday())
        creds, emps = [], {}
        for (loc, name, number, role), email in zip(ACCOUNTS, emails, strict=True):
            user = User.objects.filter(email__iexact=email).first()
            pw = None
            if user is None:
                pw = password or new_password()
                validate_password(pw)
                user = User.objects.create_user(email=email, password=pw)
                emp = Employee.objects.create(organisation=org, user=user, number=number, email=email, name=name,
                                              joining_date=start, employment_type="full_time")
                EmploymentHistory.objects.create(employee=emp, org_unit=unit, designation=name.replace("Review ", ""),
                                                 effective=Range(start, None, "[)"))
                if role:
                    RoleGrant.objects.create(user=user, role=role, effective_from=start)
            else:
                emp = user.employee
                if reset or not user.is_active:
                    pw = password or new_password()
                    validate_password(pw)
                    user.set_password(pw)
                    user.is_active = True
                    user.save(update_fields=["password", "is_active"])
            emps[loc] = emp
            creds.append((email, name, role or "employee", pw))
        # reporting lines: admin <- manager <- (pm, member)
        for who, boss in (("manager", "admin"), ("pm", "manager"), ("member", "manager")):
            if not ReportingAssignment.objects.filter(employee=emps[who]).exists():
                ReportingAssignment.objects.create(employee=emps[who], manager=emps[boss], effective=Range(start, None, "[)"))
        ensure_default_activities(org)
        proj, created = Project.objects.get_or_create(organisation=org, code="REVIEW-1",
                                                      defaults={"name": "Website Revamp (sample)", "owner": emps["pm"], "client": "Sample Client"})
        if created:
            tasks = [Task.objects.create(project=proj, name=n, created_by=emps["pm"]) for n in ("Design", "Build", "Testing")]
            for who, pct in (("pm", 50), ("member", 100)):
                Allocation.objects.create(employee=emps[who], project=proj, effective=Range(start, None, "[)"), percent=pct,
                                          approver=emps["admin"])
            sheet = Timesheet.objects.create(employee=emps["member"], week_start=monday - datetime.timedelta(weeks=1),
                                             status="submitted", revision=3)
            for d in range(5):
                TimeEntry.objects.create(timesheet=sheet, work_date=sheet.week_start + datetime.timedelta(days=d),
                                         task=tasks[d % 3], minutes=480)
        self.stdout.write("Review accounts (passwords are shown ONCE; hand them over securely, never by chat or email in plain text):")
        for email, name, role, pw in creds:
            self.stdout.write(f"  {email:36} {name:24} {role:16} " + (pw if pw else "(already exists; use --reset for a new password)"))
        self.stdout.write("When the review is over run: python manage.py seed_review --deactivate")
