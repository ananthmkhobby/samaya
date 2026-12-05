import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Notification, Outbox

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def notify(recipient, event, dedupe_key, title, body="", deep_link="", email=True) -> bool:
    """Idempotent: the same (recipient, dedupe_key) never produces a second notification or email (T15).
    Returns True when newly created. Call inside the transaction of the state change (transactional outbox)."""
    try:
        with transaction.atomic():
            Notification.objects.create(recipient=recipient, event=event, dedupe_key=dedupe_key, title=title[:200],
                                        body=body[:500], deep_link=deep_link)
            if email and recipient.email:
                Outbox.objects.create(dedupe_key=f"{recipient.id}:{dedupe_key}", to_email=recipient.email,
                                      subject=title[:200], body=f"{body}\n\n{deep_link}".strip())
    except IntegrityError:
        return False
    return True


def process_outbox(send=None, batch=50, now=None) -> dict:
    """Worker entry point. Claims rows with FOR UPDATE SKIP LOCKED so several workers never double-send."""
    now = now or timezone.now()
    sent = failed = 0
    with transaction.atomic():
        rows = list(Outbox.objects.select_for_update(skip_locked=True)
                    .filter(status=Outbox.PENDING, next_attempt_at__lte=now).order_by("next_attempt_at")[:batch])
        for r in rows:
            try:
                (send or _django_send)(r)
                r.status, r.attempts = Outbox.SENT, r.attempts + 1
                sent += 1
            except Exception as e:  # provider failure: retry with exponential backoff, then dead-letter as FAILED
                r.attempts += 1
                r.last_error = f"{type(e).__name__}"[:300]
                if r.attempts >= MAX_ATTEMPTS:
                    r.status = Outbox.FAILED
                else:
                    r.next_attempt_at = now + timedelta(minutes=2 ** r.attempts)
                failed += 1
                log.warning("outbox send failed id=%s attempts=%s", r.id, r.attempts)
            r.save(update_fields=["status", "attempts", "next_attempt_at", "last_error"])
    return {"sent": sent, "failed": failed}


def _django_send(row):
    send_mail(row.subject, row.body, None, [row.to_email], fail_silently=False)
