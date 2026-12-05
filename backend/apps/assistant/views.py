from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.errors import NotFound
from apps.common.idempotency import idempotent
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import gateway, orchestrator
from .models import ActionProposal, Conversation


class MessageIn(serializers.Serializer):
    content = serializers.CharField(max_length=4000)


class ConfirmIn(serializers.Serializer):
    reason = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


def _conv(scope, pk) -> Conversation:
    try:
        return Conversation.objects.get(pk=pk, owner_id=scope.employee_id, retention_expires_at__gt=timezone.now())
    except Exception:
        raise NotFound("Not found.")                       # other people's conversations are indistinguishable from missing


def _proposal_out(p: ActionProposal):
    return {**p.preview, "state": p.state, "result": p.result}


class Conversations(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        qs = Conversation.objects.filter(owner_id=scope_for(request).employee_id, retention_expires_at__gt=timezone.now()).order_by("-created_at")[:50]
        return Response([{"id": str(c.id), "created_at": c.created_at} for c in qs])

    def post(self, request):
        scope = scope_for(request)
        from apps.organisation.models import Employee
        c = orchestrator.new_conversation(Employee.objects.get(pk=scope.employee_id))
        return Response({"id": str(c.id)}, status=201)


class ConversationDetail(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        c = _conv(scope_for(request), pk)
        return Response({"id": str(c.id), "messages": [{"id": str(m.id), "role": m.role, "content": m.content, "events": m.events,
                                                       "created_at": m.created_at} for m in c.messages.all()[:200]]})


class Messages(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        scope = scope_for(request)
        c = _conv(scope, pk)
        s = MessageIn(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(orchestrator.handle_message(scope, c, s.validated_data["content"]))


class ActionDetail(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        return Response(_proposal_out(gateway.get_proposal(scope_for(request), pk)))


class ActionConfirm(APIView):
    permission_classes = [HasEmployeeScope]

    @idempotent
    def post(self, request, pk):
        s = ConfirmIn(data=request.data)
        s.is_valid(raise_exception=True)
        out = gateway.confirm(scope_for(request), pk, request.headers["Idempotency-Key"], s.validated_data["reason"])
        return Response(out)


class ActionCancel(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        return Response(gateway.cancel(scope_for(request), pk))
