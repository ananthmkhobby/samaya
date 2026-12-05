from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import services
from .models import Holiday


class HolidayIn(serializers.Serializer):
    date = serializers.DateField()
    name = serializers.CharField(max_length=150)
    location = serializers.CharField(max_length=60, required=False, allow_blank=True)


class LeaveIn(serializers.Serializer):
    employee_id = serializers.UUIDField()
    date = serializers.DateField()
    minutes = serializers.IntegerField(min_value=1, max_value=1440)
    leave_type = serializers.CharField(max_length=40)
    paid = serializers.BooleanField(required=False, default=True)
    source_id = serializers.CharField(max_length=100, required=False, allow_blank=True)


class Holidays(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        qs = Holiday.objects.filter(organisation_id=scope_for(request).organisation_id).order_by("date")[:400]
        return Response([{"id": str(h.id), "date": h.date.isoformat(), "name": h.name, "location": h.location} for h in qs])

    def post(self, request):
        s = HolidayIn(data=request.data)
        s.is_valid(raise_exception=True)
        h = services.add_holiday(scope_for(request), **s.validated_data)
        return Response({"id": str(h.id), "date": h.date.isoformat(), "name": h.name}, status=201)


class LeaveRecords(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request):
        s = LeaveIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        r = services.record_leave(scope_for(request), d["employee_id"], d["date"], d["minutes"], d["leave_type"],
                                  d["paid"], d.get("source_id", ""))
        return Response({"id": str(r.id), "date": r.date.isoformat(), "minutes": r.minutes}, status=201)
