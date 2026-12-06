from django.http import HttpResponse
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditEvent
from apps.audit.services import verify_chain
from apps.common.errors import Forbidden, NotFound
from apps.common.idempotency import idempotent
from apps.common.pagination import StandardPagination
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import exports, services


class ReportView(APIView):
    permission_classes = [HasEmployeeScope]
    report = ""

    def get(self, request):
        scope = scope_for(request)
        if not services.can_run(scope, self.report):
            raise Forbidden("You cannot run this report.")
        return Response(services.REPORTS[self.report](scope, request.query_params.dict()))


class Effort(ReportView):
    report = "effort"


class Utilisation(ReportView):
    report = "utilisation"


class Compliance(ReportView):
    report = "compliance"


class AllocationsReport(ReportView):
    report = "allocations"


class MyProjects(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        return Response({"results": services.my_projects(scope_for(request))})


class ProjectEffort(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        return Response(services.project_effort(scope_for(request), request.query_params.dict()))


class ExportIn(serializers.Serializer):
    report = serializers.ChoiceField(choices=list(services.REPORTS))
    params = serializers.DictField(child=serializers.CharField(max_length=200, allow_blank=True), required=False, default=dict)


class Exports(APIView):
    permission_classes = [HasEmployeeScope]

    @idempotent
    def post(self, request):
        s = ExportIn(data=request.data)
        s.is_valid(raise_exception=True)
        job = exports.create_export(scope_for(request), s.validated_data["report"], s.validated_data["params"])
        return Response({"id": str(job.id), "status": job.status, "rows": job.row_count, "expires_at": job.expires_at}, status=201)


class ExportDownload(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        job = exports.get_download(scope_for(request), pk)
        resp = HttpResponse(job.content, content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="samaya-{job.report}-{str(job.id)[:8]}.csv"'
        return resp


class AuditList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        scope = scope_for(request)
        if not scope.is_admin:
            raise Forbidden("Only administrators can view the audit log.")
        qs = AuditEvent.objects.order_by("-id")
        q = request.query_params
        for p, f in (("object_type", "object_type"), ("object_id", "object_id"), ("action", "action"), ("actor_id", "actor_id")):
            if q.get(p):
                try:
                    qs = qs.filter(**{f: q[p]})
                    list(qs[:1])
                except Exception:
                    raise NotFound("Not found.")
        pg = StandardPagination()
        page = pg.paginate_queryset(qs, request)
        return pg.get_paginated_response([{"id": a.id, "at": a.created_at, "actor_id": str(a.actor_id) if a.actor_id else None, "action": a.action,
                                           "object_type": a.object_type, "object_id": a.object_id, "before": a.before, "after": a.after,
                                           "correlation_id": a.correlation_id} for a in page])


class AuditVerify(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        if not scope_for(request).is_admin:
            raise Forbidden("Only administrators can verify the audit log.")
        broken = verify_chain()
        return Response({"intact": broken is None, "first_broken_id": broken})
