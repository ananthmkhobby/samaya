import datetime

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.errors import NotFound
from apps.common.idempotency import idempotent
from apps.common.pagination import StandardPagination
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for
from apps.timesheets import selectors as ts_sel
from apps.timesheets.services import sheet_view

from . import services
from .models import TimesheetRevision


class Transition(serializers.Serializer):
    expected_revision = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class BulkIn(serializers.Serializer):
    class Item(serializers.Serializer):
        id = serializers.UUIDField()
        expected_revision = serializers.IntegerField(min_value=1)
    items = Item(many=True)


class PeriodIn(serializers.Serializer):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class DelegationIn(serializers.Serializer):
    delegate_id = serializers.UUIDField()
    start = serializers.DateField()
    end = serializers.DateField()


def _act(fn_name, needs_reason=False):
    class View(APIView):
        permission_classes = [HasEmployeeScope]

        @idempotent
        def post(self, request, pk):
            s = Transition(data=request.data)
            s.is_valid(raise_exception=True)
            fn = getattr(services, fn_name)
            args = [scope_for(request), pk, s.validated_data["expected_revision"]]
            if fn_name in ("submit",):
                args.append(s.validated_data["reason"])
            elif needs_reason:
                args.append(s.validated_data["reason"])
            sheet = fn(*args)
            return Response(sheet_view(sheet))
    return View


Submit = _act("submit")
Recall = _act("recall")
Approve = _act("approve")
Return = _act("return_sheet", True)
Reopen = _act("reopen", True)


class Pending(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        p = StandardPagination()
        page = p.paginate_queryset(services.pending_for(scope_for(request)), request)
        return p.get_paginated_response([{
            "id": str(t.id), "employee_id": str(t.employee_id), "employee_name": t.employee.name, "week_start": t.week_start.isoformat(),
            "revision": t.revision, "late": t.late, "submitted_at": t.latest_submitted_at} for t in page])


class BulkApprove(APIView):
    permission_classes = [HasEmployeeScope]

    @idempotent
    def post(self, request):
        s = BulkIn(data=request.data)
        s.is_valid(raise_exception=True)
        items = [dict(i) for i in s.validated_data["items"]]
        return Response(services.bulk_approve(scope_for(request), items))


class Revisions(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        sheet = ts_sel.get_timesheet(scope_for(request), pk)          # same visibility as the sheet itself
        revs = TimesheetRevision.objects.filter(timesheet=sheet).order_by("revision", "kind")[:200]
        events = sheet.events.order_by("created_at")[:200]
        return Response({"revisions": [{"revision": r.revision, "kind": r.kind, "created_at": r.created_at, "snapshot": r.snapshot} for r in revs],
                         "events": [{"action": e.action, "from": e.from_status, "to": e.to_status, "revision": e.revision,
                                     "reason": e.reason, "actor_id": str(e.actor_id) if e.actor_id else None, "at": e.created_at} for e in events]})


class PeriodLockView(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, week_start, action):
        try:
            ws = datetime.date.fromisoformat(week_start)
            if action not in ("lock", "unlock"):
                raise ValueError
        except ValueError:
            raise NotFound("Not found.")
        s = PeriodIn(data=request.data)
        s.is_valid(raise_exception=True)
        scope = scope_for(request)
        if action == "lock":
            return Response({"sheets_locked": services.lock_period(scope, ws, s.validated_data["reason"])})
        services.unlock_period(scope, ws, s.validated_data["reason"])
        return Response({"unlocked": True})


class Delegations(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request):
        s = DelegationIn(data=request.data)
        s.is_valid(raise_exception=True)
        d = services.create_delegation(scope_for(request), **s.validated_data)
        return Response({"id": str(d.id)}, status=201)
