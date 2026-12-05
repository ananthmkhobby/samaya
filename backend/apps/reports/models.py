import uuid

from django.db import models


class ExportJob(models.Model):
    QUEUED, RUNNING, DONE, FAILED = "queued", "running", "done", "failed"
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey("organisation.Employee", on_delete=models.PROTECT, related_name="exports")
    report = models.CharField(max_length=30)
    params = models.JSONField(default=dict)
    scope_signature = models.CharField(max_length=64)      # roles+employee at generation time; rechecked at download
    status = models.CharField(max_length=8, default=QUEUED)
    row_count = models.PositiveIntegerField(default=0)
    content = models.TextField(blank=True)                 # CSV; bounded by MAX_ROWS; purged at expiry
    error = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
