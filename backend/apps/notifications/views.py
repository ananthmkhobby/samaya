import datetime

from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.errors import NotFound
from apps.common.pagination import StandardPagination
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for
from apps.compliance.reminders import remind_manually

from .models import Notification


class Inbox(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        scope = scope_for(request)
        qs = Notification.objects.filter(recipient_id=scope.employee_id).order_by("-created_at")   # own inbox only
        p = StandardPagination()
        page = p.paginate_queryset(qs, request)
        resp = p.get_paginated_response([{"id": str(n.id), "event": n.event, "title": n.title, "body": n.body, "deep_link": n.deep_link,
                                          "read": n.read_at is not None, "created_at": n.created_at} for n in page])
        resp.data["unread"] = Notification.objects.filter(recipient_id=scope.employee_id, read_at__isnull=True).count()
        return resp


class MarkRead(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        n = Notification.objects.filter(pk=pk, recipient_id=scope_for(request).employee_id).first() if _is_uuid(pk) else None
        if n is None:
            raise NotFound("Not found.")
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response({"read": True})


def _is_uuid(v):
    import uuid
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


class ReminderIn(serializers.Serializer):
    employee_ids = serializers.ListField(child=serializers.UUIDField(), min_length=1, max_length=200)
    week_start = serializers.DateField()


class Reminders(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request):
        s = ReminderIn(data=request.data)
        s.is_valid(raise_exception=True)
        scope = scope_for(request)
        return Response(remind_manually(scope, s.validated_data["employee_ids"], s.validated_data["week_start"], datetime.date.today()))
