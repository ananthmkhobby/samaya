import csv
import datetime
import hashlib
import io

from django.core.cache import cache
from django.utils import timezone

from apps.audit import services as audit
from apps.common.errors import DomainError, Forbidden, NotFound
from apps.common.scope import Scope

from . import services
from .models import ExportJob

FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")
RETENTION = datetime.timedelta(hours=24)
MAX_EXPORTS_PER_HOUR = 10


def safe_cell(v):
    """Spreadsheet formula-injection guard: text cells that could be read as formulas are neutralised with a leading quote."""
    if isinstance(v, str) and v.startswith(FORMULA_PREFIX):
        return "'" + v
    return v


def scope_signature(scope: Scope) -> str:
    return hashlib.sha256(f"{scope.employee_id}|{sorted(scope.roles)}".encode()).hexdigest()


def create_export(scope: Scope, report: str, params: dict) -> ExportJob:
    if report not in services.REPORTS or not services.can_run(scope, report):
        raise Forbidden("You cannot export this report.")
    key = f"export:{scope.employee_id}:{timezone.now():%Y%m%d%H}"
    n = cache.get_or_set(key, 0, 3700)
    if n >= MAX_EXPORTS_PER_HOUR:
        raise DomainError("Export limit reached. Try again later.", code="rate_limited")
    cache.incr(key)
    job = ExportJob.objects.create(owner_id=scope.employee_id, report=report, params=params, scope_signature=scope_signature(scope),
                                   expires_at=timezone.now() + RETENTION)
    run_export(job, scope)
    return job


def run_export(job: ExportJob, scope: Scope):
    job.status = ExportJob.RUNNING
    job.save(update_fields=["status"])
    try:
        data = services.REPORTS[job.report](scope, dict(job.params))
        rows = data["rows"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow([f"# report={job.report}", f"generated={timezone.now().isoformat()}", f"timezone={timezone.get_current_timezone_name()}",
                    f"basis={','.join(data.get('basis', []))}", f"filters={_filters(job.params)}"])
        if rows:
            cols = list(rows[0].keys())
            w.writerow(cols)
            for r in rows:
                w.writerow([safe_cell(r.get(c)) for c in cols])
        job.content, job.row_count, job.status = buf.getvalue(), len(rows), ExportJob.DONE
        job.save(update_fields=["content", "row_count", "status"])
        audit.record(scope.user_id, "export.create", "ExportJob", job.id, None, {"report": job.report, "rows": job.row_count, "params": job.params})
    except DomainError as e:
        job.status, job.error = ExportJob.FAILED, e.message[:200]
        job.save(update_fields=["status", "error"])
        raise


def _filters(params):
    return ";".join(f"{k}={v}" for k, v in sorted(params.items()))


def get_download(scope: Scope, job_id):
    """Permission is RE-CHECKED at download time (owner, unchanged authority, not expired)."""
    try:
        job = ExportJob.objects.get(pk=job_id, owner_id=scope.employee_id)
    except Exception:
        raise NotFound("Not found.")
    if job.expires_at < timezone.now():
        raise NotFound("Not found.")
    if job.scope_signature != scope_signature(scope) or not services.can_run(scope, job.report):
        raise Forbidden("Your access has changed; request a new export.")
    if job.status != ExportJob.DONE:
        raise DomainError("Export is not ready.", code="not_ready")
    audit.record(scope.user_id, "export.download", "ExportJob", job.id, None, {"report": job.report})
    return job


def purge_expired() -> int:
    n, _ = ExportJob.objects.filter(expires_at__lt=timezone.now()).delete()
    return n
