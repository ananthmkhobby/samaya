import datetime

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.errors import DomainError
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import selectors, services


class EntryIn(serializers.Serializer):
    work_date = serializers.DateField()
    task_id = serializers.UUIDField(required=False, allow_null=True)
    activity_id = serializers.UUIDField(required=False, allow_null=True)
    minutes = serializers.IntegerField(min_value=0, max_value=1440)
    remarks = serializers.CharField(max_length=300, required=False, allow_blank=True)


class GridIn(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=1)
    entries = EntryIn(many=True)


class WeekIn(serializers.Serializer):
    week_start = serializers.DateField()


class TimesheetList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        scope = scope_for(request)
        qs = selectors.timesheets_for(scope)
        if request.query_params.get("week_start"):
            try:
                qs = qs.filter(week_start=datetime.date.fromisoformat(request.query_params["week_start"]))
            except ValueError:
                raise DomainError("Invalid week_start.", {"week_start": ["invalid"]})
        if request.query_params.get("employee_id"):
            qs = qs.filter(employee_id=request.query_params["employee_id"])
        return Response([{"id": str(t.id), "employee_id": str(t.employee_id), "week_start": t.week_start.isoformat(),
                          "status": t.status, "revision": t.revision} for t in qs.order_by("-week_start")[:100]])

    def post(self, request):
        s = WeekIn(data=request.data)
        s.is_valid(raise_exception=True)
        sheet = services.get_or_create_own_sheet(scope_for(request), s.validated_data["week_start"])
        return Response(services.sheet_view(sheet), status=200)


class TimesheetDetail(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        return Response(services.sheet_view(selectors.get_timesheet(scope_for(request), pk)))


class TimesheetEntries(APIView):
    permission_classes = [HasEmployeeScope]

    def put(self, request, pk):
        s = GridIn(data=request.data)
        s.is_valid(raise_exception=True)
        sheet = services.replace_entries(scope_for(request), pk, s.validated_data["expected_revision"],
                                         [dict(e) for e in s.validated_data["entries"]])
        return Response(services.sheet_view(sheet))
