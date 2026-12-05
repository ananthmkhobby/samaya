import datetime
import uuid

import pytest
from psycopg.types.range import Range

from apps.assistant import tools
from apps.audit.models import AuditEvent
from apps.identity.models import RoleGrant
from apps.projects.models import Task
from apps.reports import exports, services
from apps.reports.models import ExportJob
from apps.timesheets.models import Timesheet, TimeEntry
from .conftest import MONDAY, START, login_as, make_employee

pytestmark = pytest.mark.django_db
H = lambda: {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex}
D = lambda n: MONDAY + datetime.timedelta(days=n)
RANGE = {"from": MONDAY.isoformat(), "to": D(6).isoformat()}


def sheet(emp, status, rows, week=MONDAY):
    s = Timesheet.objects.create(employee=emp, week_start=week, status=status)
    for day, task, minutes in rows:
        TimeEntry.objects.create(timesheet=s, work_date=week + datetime.timedelta(days=day), task=task, minutes=minutes)
    return s


@pytest.fixture
def data(world, work):
    sheet(world["a1"], "approved", [(0, work["ta"], 480), (1, work["tb"], 240)])
    sheet(world["b1"], "approved", [(0, work["ta"], 300)])
    sheet(world["mgr_a"], "submitted", [(0, work["ta"], 100)])
    sheet(world["admin"], "draft", [(0, work["ta"], 60)], week=MONDAY - datetime.timedelta(days=7))
    return work


def get(c, url, **q):
    return c.get(url, q)


# ---------------------------------------------------------------- reports: scope, basis, reconciliation
def test_T16_effort_totals_reconcile_with_source_entries(world, data):
    r = login_as(world["admin"]).get("/api/v1/reports/effort/", {**RANGE, "group_by": "employee,task"}).data
    src = sum(TimeEntry.objects.filter(timesheet__status="approved").values_list("minutes", flat=True))
    assert r["basis"] == ["approved"] and r["total_minutes"] == src == 480 + 240 + 300
    assert sum(x["minutes"] for x in r["rows"]) == r["total_minutes"] and r["distinct_task_count"] == 2


def test_distinct_task_count_uses_ids_not_names(world, data):
    twin = Task.objects.create(project=data["proj"], name="Task A", created_by=world["admin"])      # same name, different task
    sheet(world["a1"], "approved", [(0, twin, 30)], week=MONDAY + datetime.timedelta(days=14))
    r = login_as(world["admin"]).get("/api/v1/reports/effort/", {"from": MONDAY.isoformat(), "to": D(20).isoformat(), "group_by": "project"}).data
    assert r["distinct_task_count"] == 3


def test_draft_submitted_approved_are_never_mixed_silently(world, data):
    a = login_as(world["admin"])
    for basis, expect in (("approved", 1020), ("submitted", 100), ("draft", 0)):
        assert a.get("/api/v1/reports/effort/", {**RANGE, "basis": basis}).data["total_minutes"] == expect
    both = a.get("/api/v1/reports/effort/", {**RANGE, "basis": "approved,submitted", "group_by": "status"}).data
    assert {x["timesheet__status"]: x["minutes"] for x in both["rows"]} == {"approved": 1020, "submitted": 100}
    assert a.get("/api/v1/reports/effort/", {**RANGE, "basis": "bogus"}).status_code == 400


def test_T02_manager_report_scope_and_no_leak(world, data):
    ma = login_as(world["mgr_a"])
    r = ma.get("/api/v1/reports/effort/", {**RANGE, "group_by": "employee", "basis": "approved,submitted"}).data
    assert {x["timesheet__employee__number"] for x in r["rows"]} == {"E1", "M1"}              # self + own report only
    assert ma.get("/api/v1/reports/effort/", {**RANGE, "employee_id": str(world["b1"].id)}).status_code == 404
    assert ma.get("/api/v1/reports/effort/", {**RANGE, "employee_id": str(uuid.uuid4())}).status_code == 404   # same as missing
    emp = login_as(world["a1"]).get("/api/v1/reports/effort/", {**RANGE, "group_by": "employee"}).data
    assert [x["timesheet__employee__number"] for x in emp["rows"]] == ["E1"]


def test_finance_is_forced_to_approved_and_cannot_see_compliance(world, data):
    fin = make_employee(world["org"], world["eng"], "F1", "fin@x.com", manager=world["admin"], role="finance")
    c = login_as(fin)
    r = c.get("/api/v1/reports/effort/", {**RANGE, "basis": "draft,submitted"}).data
    assert r["basis"] == ["approved"] and r["total_minutes"] == 1020                     # sees org-wide, approved only
    assert c.get("/api/v1/reports/compliance/", {"week_start": MONDAY.isoformat()}).status_code == 403


def test_employee_cannot_run_manager_reports(world, data):
    c = login_as(world["a1"])
    assert c.get("/api/v1/reports/compliance/", {"week_start": MONDAY.isoformat()}).status_code == 403
    assert c.get("/api/v1/reports/utilisation/", RANGE).status_code == 403


def test_range_validation(world, data):
    a = login_as(world["admin"])
    assert a.get("/api/v1/reports/effort/", {"from": "2026-01-01", "to": "2028-01-01"}).status_code == 400
    assert a.get("/api/v1/reports/effort/", {"from": "x", "to": "y"}).status_code == 400
    assert a.get("/api/v1/reports/effort/", {**RANGE, "group_by": "password"}).status_code == 400


def test_T12_department_is_effective_dated_not_current(world, data):
    from apps.organisation.models import EmploymentHistory
    h = EmploymentHistory.objects.get(employee=world["a1"])
    h.effective = Range(START, D(1), "[)")                         # Engineering until Tue; then Operations
    h.save()
    EmploymentHistory.objects.create(employee=world["a1"], org_unit=world["ops"], designation="Engineer", effective=Range(D(1), None, "[)"))
    r = login_as(world["admin"]).get("/api/v1/reports/effort/", {**RANGE, "group_by": "department", "employee_id": str(world["a1"].id)}).data
    assert {x["dept"]: x["minutes"] for x in r["rows"]} == {"Engineering": 480, "Operations": 240}


def test_utilisation_ratios_and_zero_denominator_is_na(world, data):
    ma = login_as(world["mgr_a"])
    r = ma.get("/api/v1/reports/utilisation/", {**RANGE, "basis": "approved"}).data
    row = next(x for x in r["rows"] if x["employee"] == "E1")
    assert row["capacity_minutes"] == 2400 and row["productive_minutes"] == 720 and row["productive_utilisation"] == 0.3
    # full-week leave => zero capacity => N/A, not a division error
    for d in range(5):
        ma.post("/api/v1/leave-records/", {"employee_id": str(world["a1"].id), "date": D(d).isoformat(), "minutes": 480, "leave_type": "x"}, format="json")
    r = ma.get("/api/v1/reports/utilisation/", {**RANGE, "basis": "approved"}).data
    row = next(x for x in r["rows"] if x["employee"] == "E1")
    assert row["capacity_minutes"] == 0 and row["productive_utilisation"] is None


def test_compliance_report_counts_and_exempt_excluded(world, data):
    ma = login_as(world["mgr_a"])
    r = ma.get("/api/v1/reports/compliance/", {"week_start": MONDAY.isoformat()}).data
    assert r["eligible"] == 2 and r["completed"] == 2 and r["compliance"] == 1.0           # a1 approved + mgr_a submitted
    Timesheet.objects.filter(employee=world["a1"]).update(exempt=True)
    r = ma.get("/api/v1/reports/compliance/", {"week_start": MONDAY.isoformat()}).data
    assert r["eligible"] == 1 and r["counts"]["exempt"] == 1
    far = services.compliance(world_scope(world["b1"]), {"week_start": D(70).isoformat()})     # b1 sees only self; no sheet that week
    assert far["eligible"] == 1 and far["completed"] == 0 and far["compliance"] == 0.0
    assert services._ratio(0, 0) is None


def world_scope(emp):
    from apps.common.scope import build_scope
    return build_scope(emp.user)


def test_allocation_report_planned_vs_actual(world, data):
    r = login_as(world["mgr_a"]).get("/api/v1/reports/allocations/", {"week_start": MONDAY.isoformat()}).data
    row = next(x for x in r["rows"] if x["employee"] == "E1")
    assert row["planned_minutes"] == 2400 and row["actual_minutes"] == 720
    assert not any(x["employee"] == "E2" for x in r["rows"])


# ---------------------------------------------------------------- exports
def test_export_csv_formula_injection_and_metadata(world, data):
    Task.objects.filter(pk=data["tb"].pk).update(name='=HYPERLINK("http://evil","x")')
    c = login_as(world["admin"])
    r = c.post("/api/v1/exports/", {"report": "effort", "params": {**RANGE, "group_by": "task"}}, format="json", **H())
    assert r.status_code == 201 and r.data["rows"] == 2
    csv_text = c.get(f"/api/v1/exports/{r.data['id']}/download/").content.decode()
    lines = csv_text.splitlines()
    assert lines[0].startswith("# report=effort") and "timezone=" in lines[0] and "basis=approved" in lines[0]
    assert "'=HYPERLINK" in csv_text and ",=HYPERLINK" not in csv_text
    assert AuditEvent.objects.filter(action__in=["export.create", "export.download"]).count() == 2
    assert exports.safe_cell("+1+1") == "'+1+1" and exports.safe_cell("@x") == "'@x" and exports.safe_cell(5) == 5 and exports.safe_cell("ok") == "ok"


def test_export_download_is_owner_only_and_rechecked(world, data):
    ma = login_as(world["mgr_a"])
    job = ma.post("/api/v1/exports/", {"report": "effort", "params": RANGE}, format="json", **H()).data
    url = f"/api/v1/exports/{job['id']}/download/"
    assert ma.get(url).status_code == 200
    assert login_as(world["admin"]).get(url).status_code == 404                  # even an admin cannot fetch someone else's file
    assert login_as(world["b1"]).get(url).status_code == 404
    RoleGrant.objects.filter(user=world["mgr_a"].user, role="manager").delete()   # authority revoked after generation
    assert login_as(world["mgr_a"]).get(url).status_code == 403
    ExportJob.objects.filter(pk=job["id"]).update(expires_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC))
    assert ma.get(url).status_code == 404
    assert exports.purge_expired() == 1


def test_export_scope_matches_report_scope_and_permissions(world, data):
    ma = login_as(world["mgr_a"])
    job = ma.post("/api/v1/exports/", {"report": "effort", "params": {**RANGE, "group_by": "employee", "basis": "approved,submitted"}},
                  format="json", **H()).data
    body = ma.get(f"/api/v1/exports/{job['id']}/download/").content.decode()
    assert "E1" in body and "M1" in body and "E2" not in body                      # nothing from team B in the file
    a1 = login_as(world["a1"])
    assert a1.post("/api/v1/exports/", {"report": "compliance", "params": {"week_start": MONDAY.isoformat()}}, format="json", **H()).status_code == 403
    assert ma.post("/api/v1/exports/", {"report": "nope", "params": {}}, format="json", **H()).status_code == 400


def test_export_rate_limit(world, data):
    a = login_as(world["admin"])
    codes = [a.post("/api/v1/exports/", {"report": "effort", "params": RANGE}, format="json", **H()).status_code for _ in range(11)]
    assert codes[:10] == [201] * 10 and codes[10] == 400


# ---------------------------------------------------------------- audit views
def test_audit_log_admin_only_and_chain_verify(world, data):
    login_as(world["admin"]).post("/api/v1/exports/", {"report": "effort", "params": RANGE}, format="json", **H())
    assert login_as(world["mgr_a"]).get("/api/v1/audit/").status_code == 403
    assert login_as(world["mgr_a"]).get("/api/v1/audit/verify/").status_code == 403
    a = login_as(world["admin"])
    r = a.get("/api/v1/audit/", {"action": "export.create"}).data
    assert r["count"] == 1 and r["results"][0]["object_type"] == "ExportJob"
    assert a.get("/api/v1/audit/", {"actor_id": "not-a-uuid"}).status_code == 404
    assert a.get("/api/v1/audit/verify/").data == {"intact": True, "first_broken_id": None}


# ---------------------------------------------------------------- manager conversational reporting (T20 etc.)
def chat(c, text):
    conv = c.post("/api/v1/assistant/conversations/", {}, format="json").data["id"]
    r = c.post(f"/api/v1/assistant/conversations/{conv}/messages/", {"content": text}, format="json")
    assert r.status_code == 200, r.data
    return r.data["message"]["content"]


def test_manager_chat_compliance_and_scoped_effort(world, data):
    from django.utils import timezone
    ma = login_as(world["mgr_a"])
    txt = chat(ma, "Who hasn't submitted their timesheet?")
    assert "completed" in txt and "E2" not in txt and "Bob" not in txt
    # effort for own report via tool with explicit range
    scope = world_scope(world["mgr_a"])
    ctx = tools.Ctx(scope=scope, employee=world["mgr_a"], conversation=None, today=timezone.localdate())
    ok = tools.run_tool(ctx, "get_employee_task_effort", {"employee": "E1", "from_date": MONDAY.isoformat(), "to_date": D(6).isoformat()})
    assert {t["task"]: t["minutes"] for t in ok["tasks"]} == {"Task A": 480, "Task B": 240}
    assert ok["basis"] == ["approved"]


def test_T20_chat_about_unauthorised_employee_discloses_nothing(world, data):
    scope = world_scope(world["mgr_a"])
    from django.utils import timezone
    ctx = tools.Ctx(scope=scope, employee=world["mgr_a"], conversation=None, today=timezone.localdate())
    args = {"employee": "E2", "from_date": MONDAY.isoformat(), "to_date": D(6).isoformat()}
    other = tools.run_tool(ctx, "get_employee_task_effort", args)                                   # real employee, other team
    ghost = tools.run_tool(ctx, "get_employee_task_effort", {**args, "employee": "E9999"})          # does not exist
    assert other == ghost and "tasks" not in other                                                    # indistinguishable, no hours
    by_name = tools.run_tool(ctx, "get_employee_task_effort", {**args, "employee": world["b1"].name})
    assert by_name == ghost
    c = login_as(world["mgr_a"])
    assert "couldn't find" in chat(c, "How many hours did E2 spend on Task A?")


def test_employee_cannot_use_manager_tools_even_if_model_asks(world, data):
    from apps.assistant import orchestrator, providers
    from apps.assistant.models import AIUsageEvent

    class Asks:
        name, model = "asks", "x"
        n = 0

        def complete(self, system, messages, tools_):
            Asks.n += 1
            if Asks.n == 1:
                assert "get_team_compliance" not in {t["name"] for t in tools_}           # not even offered
                return providers.ProviderResult(tool_calls=[{"id": "1", "name": "get_team_compliance", "args": {}}])
            return providers.ProviderResult(text="done")
    scope = world_scope(world["a1"])
    conv = orchestrator.new_conversation(world["a1"])
    out = orchestrator.handle_message(scope, conv, "team compliance", provider=Asks())
    assert out["events"] == [] and AIUsageEvent.objects.get().outcome == "rejected_tool"
    assert "completed" not in chat(login_as(world["a1"]), "who hasn't submitted").lower()     # employee gets a refusal, no team data


def test_manager_tools_visible_to_managers_only(world):
    assert "get_team_compliance" in tools.tools_for(world_scope(world["mgr_a"]))
    assert "get_team_compliance" not in tools.tools_for(world_scope(world["a1"]))
    assert not any(n.startswith(("approve", "confirm", "return")) for n in tools.tools_for(world_scope(world["admin"])))   # reads only


def test_retention_purge_task(world, data):
    from apps.assistant import orchestrator
    from apps.assistant.models import Conversation
    from apps.compliance import tasks
    c = orchestrator.new_conversation(world["a1"])
    Conversation.objects.filter(pk=c.pk).update(retention_expires_at=datetime.datetime(2020, 1, 1, tzinfo=datetime.UTC))
    assert login_as(world["a1"]).get(f"/api/v1/assistant/conversations/{c.id}/").status_code == 404     # hidden as soon as expired
    out = tasks.retention_purge.run()
    assert out["conversation_rows"] >= 1 and not Conversation.objects.filter(pk=c.pk).exists()
