from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.idempotency import idempotent
from apps.common.pagination import StandardPagination
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import services
from .selectors import allocations_for


def alloc_out(a):
    up = a.effective.upper
    return {"id": str(a.id), "employee_id": str(a.employee_id), "project_id": str(a.project_id), "project_code": a.project.code,
            "start": a.effective.lower.isoformat(), "end_exclusive": up.isoformat() if up else None,
            "percent": str(a.percent) if a.percent is not None else None, "weekly_minutes": a.weekly_minutes,
            "override_reason": a.override_reason}


class AllocationIn(serializers.Serializer):
    employee_id = serializers.UUIDField()
    project_id = serializers.UUIDField()
    start = serializers.DateField()
    end = serializers.DateField(required=False, allow_null=True)          # inclusive last day
    percent = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False, allow_null=True)
    weekly_minutes = serializers.IntegerField(min_value=1, max_value=10080, required=False, allow_null=True)
    override_reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class EndIn(serializers.Serializer):
    end = serializers.DateField()


class AllocationList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        qs = allocations_for(scope_for(request))
        for param, field in (("employee_id", "employee_id"), ("project_id", "project_id")):
            if request.query_params.get(param):
                qs = qs.filter(**{field: request.query_params[param]})
        p = StandardPagination()
        return p.get_paginated_response([alloc_out(a) for a in p.paginate_queryset(qs, request)])

    @idempotent
    def post(self, request):
        s = AllocationIn(data=request.data)
        s.is_valid(raise_exception=True)
        a = services.create_allocation(scope_for(request), dict(s.validated_data))
        return Response(alloc_out(a), status=201)


class AllocationEnd(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        s = EndIn(data=request.data)
        s.is_valid(raise_exception=True)
        a = services.end_allocation(scope_for(request), pk, s.validated_data["end"])
        return Response(alloc_out(a))
