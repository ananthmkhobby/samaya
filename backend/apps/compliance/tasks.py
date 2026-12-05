"""Celery entry points. Business logic lives in reminders/leave_sheets/notifications; these are thin wrappers.
Periodic jobs take a Postgres advisory lock so an accidental second Beat can never double-fire (DESIGN §10)."""
import datetime
import logging
from contextlib import contextmanager

from celery import shared_task
from django.db import connection
from django.utils import timezone

log = logging.getLogger(__name__)


@contextmanager
def singleton(lock_id: int):
    with connection.cursor() as c:
        c.execute("SELECT pg_try_advisory_lock(%s)", [lock_id])
        got = c.fetchone()[0]
    try:
        yield got
    finally:
        if got:
            with connection.cursor() as c:
                c.execute("SELECT pg_advisory_unlock(%s)", [lock_id])


@shared_task
def reminder_scan():
    from .reminders import scan
    with singleton(7_340_101) as ok:
        return scan() if ok else {"skipped": "locked"}


@shared_task
def send_outbox():
    from apps.notifications.services import process_outbox
    return process_outbox()


@shared_task
def leave_sheet_generation():
    from .leave_sheets import generate_leave_only_sheets
    with singleton(7_340_102) as ok:
        if not ok:
            return {"skipped": "locked"}
        today = timezone.localdate()
        last_week = today - datetime.timedelta(days=today.weekday() + 7)
        return {"created": generate_leave_only_sheets(last_week)}


@shared_task
def heartbeat():
    from django.core.cache import cache
    cache.set("beat:heartbeat", timezone.now().isoformat(), 600)   # monitored: alert when stale (T19)


@shared_task
def retention_purge():
    """Deletes expired chat conversations (cascades messages) and expired export files."""
    from apps.assistant.models import Conversation
    from apps.reports.exports import purge_expired
    with singleton(7_340_103) as ok:
        if not ok:
            return {"skipped": "locked"}
        convs, _ = Conversation.objects.filter(retention_expires_at__lt=timezone.now()).delete()
        return {"conversation_rows": convs, "exports": purge_expired()}
