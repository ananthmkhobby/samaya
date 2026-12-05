"""Create login sessions for N demo employees so a load test can skip the (rate-limited) login endpoint. Local only."""
import json
import time

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
from django.contrib.sessions.backends.db import SessionStore
from django.core.management.base import BaseCommand, CommandError

from apps.organisation.models import Employee


class Command(BaseCommand):
    def add_arguments(self, p):
        p.add_argument("--out", required=True)
        p.add_argument("--count", type=int, default=60)

    def handle(self, *a, out, count, **kw):
        if not settings.DEBUG or settings.SETTINGS_MODULE.endswith("prod"):
            raise CommandError("Refusing outside local development.")
        rows = []
        qs = Employee.objects.select_related("user").order_by("number")[: count]
        mgr_ids = set(Employee.objects.filter(user__role_grants__role__in=["manager", "admin"]).values_list("id", flat=True))
        for e in qs:
            s = SessionStore()
            s[SESSION_KEY] = str(e.user.pk)
            s[BACKEND_SESSION_KEY] = "django.contrib.auth.backends.ModelBackend"
            s[HASH_SESSION_KEY] = e.user.get_session_auth_hash()
            s["login_at"] = time.time()
            s.create()
            rows.append({"employee_id": str(e.id), "session": s.session_key, "manager": e.id in mgr_ids})
        with open(out, "w") as f:
            json.dump(rows, f)
        self.stdout.write(f"{len(rows)} sessions written")
