"""Create the first organisation and administrator on a fresh PRODUCTION database (seed_demo is refused there).
The admin gets no password: an invitation link is emailed (and printed) so they set their own. Safe to re-run: refuses if the org exists."""
import datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from psycopg.types.range import Range

from apps.identity.accounts import send_invite
from apps.identity.models import RoleGrant, User
from apps.organisation.models import Employee, EmploymentHistory, Organisation, OrgUnit
from apps.organisation.services import ensure_default_activities


class Command(BaseCommand):
    help = "Create the first organisation, root department and administrator, then send the invitation."

    def add_arguments(self, p):
        p.add_argument("--org-name", required=True)
        p.add_argument("--org-code", required=True, help="short unique code, e.g. ACME")
        p.add_argument("--timezone", default="Asia/Kolkata")
        p.add_argument("--admin-email", required=True)
        p.add_argument("--admin-name", required=True)
        p.add_argument("--admin-number", default="A0001")

    @transaction.atomic
    def handle(self, *a, **o):
        import zoneinfo
        try:
            zoneinfo.ZoneInfo(o["timezone"])
        except Exception:
            raise CommandError(f"Unknown timezone {o['timezone']}")
        if Organisation.objects.filter(code=o["org_code"]).exists():
            raise CommandError("An organisation with that code already exists; nothing changed.")
        if User.objects.filter(email__iexact=o["admin_email"]).exists():
            raise CommandError("That email already has an account.")
        today = timezone.localdate()
        org = Organisation.objects.create(name=o["org_name"], code=o["org_code"], timezone=o["timezone"])
        unit = OrgUnit.objects.create(organisation=org, name="Head Office")
        user = User.objects.create_user(email=o["admin_email"].lower())      # unusable password until the invitation is used
        emp = Employee.objects.create(organisation=org, user=user, number=o["admin_number"], email=user.email, name=o["admin_name"],
                                      joining_date=today - datetime.timedelta(days=1), employment_type="full_time")
        EmploymentHistory.objects.create(employee=emp, org_unit=unit, designation="Administrator", effective=Range(emp.joining_date, None, "[)"))
        RoleGrant.objects.create(user=user, role="admin", effective_from=emp.joining_date)
        n = ensure_default_activities(org)
        link = send_invite(user, emp.name, raise_on_error=False)
        self.stdout.write(f"Created organisation {org.code}, root department, {n} default activities and administrator {user.email}.")
        self.stdout.write(f"Invitation link (single use, 3 days; emailed only if SMTP is configured - otherwise give it to the admin yourself):\n  {link}")
