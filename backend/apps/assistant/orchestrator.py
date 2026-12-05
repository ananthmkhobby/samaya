"""Chat orchestration: redact -> provider -> allowlisted tools -> server-rendered events. No tool can commit a write."""
import datetime
import re

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.common.errors import DomainError
from apps.common.scope import Scope

from . import providers, tools
from .models import AIUsageEvent, ChatMessage, Conversation

MAX_STEPS = 3
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LONGNUM = re.compile(r"\b\d{9,}\b")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def redact(text: str) -> str:
    """Minimise what is stored/sent: emails, long ID-like numbers, control characters."""
    return _CTRL.sub("", _LONGNUM.sub("[number]", _EMAIL.sub("[email]", text)))[: settings.AI_MAX_INPUT_CHARS]


def check_quota(employee_id):
    minute = cache.get_or_set(f"ai:m:{employee_id}:{timezone.now():%Y%m%d%H%M}", 0, 90)
    day = cache.get_or_set(f"ai:d:{employee_id}:{timezone.now():%Y%m%d}", 0, 90000)
    if minute >= settings.AI_PER_MINUTE or day >= settings.AI_PER_DAY:
        raise DomainError("You have reached the assistant usage limit. Please try again later or use the timesheet grid.",
                          code="quota_exceeded")
    cache.incr(f"ai:m:{employee_id}:{timezone.now():%Y%m%d%H%M}")
    cache.incr(f"ai:d:{employee_id}:{timezone.now():%Y%m%d}")


def new_conversation(employee) -> Conversation:
    return Conversation.objects.create(owner=employee, retention_expires_at=timezone.now() + datetime.timedelta(days=settings.CHAT_RETENTION_DAYS))


def handle_message(scope: Scope, conversation: Conversation, content: str, provider=None) -> dict:
    if not settings.AI_ENABLED:
        raise DomainError("The assistant is disabled. You can still use the timesheet grid.", code="ai_disabled")
    from apps.organisation.models import Employee
    emp = Employee.objects.select_related("organisation").get(pk=scope.employee_id)
    check_quota(emp.id)
    clean = redact(content).strip()
    if not clean:
        raise DomainError("Message is empty.", {"content": ["required"]})
    ChatMessage.objects.create(conversation=conversation, role="user", content=clean)
    history = [{"role": m.role, "content": m.content} for m in conversation.messages.order_by("-created_at")[:12]][::-1]
    ctx = tools.Ctx(scope=scope, employee=emp, conversation=conversation, today=scope.today)
    provider = provider or providers.get_provider()
    events, text, outcome = [], "", "ok"
    t0 = providers.now_ms()
    in_tok = out_tok = 0
    try:
        msgs = history
        for _step in range(MAX_STEPS):
            res = provider.complete(providers.SYSTEM_PROMPT, msgs, tools.tool_schemas(scope))
            in_tok, out_tok = in_tok + res.input_tokens, out_tok + res.output_tokens
            if not res.tool_calls:
                text = res.text
                break
            for call in res.tool_calls[:3]:
                try:
                    out = tools.run_tool(ctx, call.get("name", ""), call.get("args", {}))
                except tools.ToolRejected:
                    outcome = "rejected_tool"                       # unknown tool (e.g. "confirm_action"): refuse, nothing executes
                    out = {"type": "error", "message": "I can't do that. I can only prepare changes for you to confirm."}
                if out.get("type") == "proposal":
                    events.append({"type": "proposal", "proposal": out})
                elif out.get("type") == "clarification":
                    events.append({"type": "clarification", "data": out})
                msgs = msgs + [{"role": "tool", "call_id": call.get("id", "x"), "content": _dumps(out)}]
        else:
            text = text or "I could not finish that request. Please try rephrasing, or use the timesheet grid."
    except providers.ProviderError as e:
        outcome, text = e.kind, "The assistant is unavailable right now. Nothing was changed; you can use the timesheet grid."
    except Exception:  # never leak internals or leave partial state: tools run in savepoints and only create proposals
        outcome, text = "error", "Something went wrong. Nothing was changed; you can use the timesheet grid."
    AIUsageEvent.objects.create(actor=emp, provider=provider.name, model=provider.model, input_tokens=in_tok, output_tokens=out_tok,
                                latency_ms=providers.now_ms() - t0, outcome=outcome)
    msg = ChatMessage.objects.create(conversation=conversation, role="assistant", content=text[:4000], events=events)
    return {"message": {"id": str(msg.id), "role": "assistant", "content": msg.content}, "events": events}


def _dumps(obj):
    import json
    return json.dumps(obj, default=str)
