"""Administration endpoints: organisation policy, org units, role grants, project edit, holidays, leave, delegations, invites.
All server-side authorised through Scope; out-of-scope ids behave like missing ones."""
import datetime

from django.db import transaction
from django.db.utils import IntegrityError
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.errors import Conflict, DomainError, Forbidden, NotFound
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for
from apps.identity.accounts import send_invite_result
from apps.identity.models import RoleGrant
from apps.organisation import selectors
from apps.organisation.models import Employee, Organisation, OrgUnit


def _admin(scope):
    if not scope.is_admin:
        raise Forbidden("Administrator access required.")


POLICY_FIELDS = ["name", "timezone", "deadline_weekday", "deadline_time", "grace_working_days", "shortage_policy", "overtime_policy",
                 "correction_working_days", "daily_limit_minutes", "quiet_start", "quiet_end"]


class PolicyIn(serializers.Serializer):
    name = serializers.CharField(max_length=200, required=False)
    timezone = serializers.CharField(max_length=64, required=False)
    deadline_weekday = serializers.IntegerField(min_value=0, max_value=6, required=False)
    deadline_time = serializers.TimeField(required=False)
    grace_working_days = serializers.IntegerField(min_value=0, max_value=10, required=False)
    shortage_policy = serializers.ChoiceField(choices=["warn", "block"], required=False)
    overtime_policy = serializers.ChoiceField(choices=["warn", "block"], required=False)
    correction_working_days = serializers.IntegerField(min_value=0, max_value=10, required=False)
    daily_limit_minutes = serializers.IntegerField(min_value=60, max_value=1440, required=False)
    quiet_start = serializers.TimeField(required=False)
    quiet_end = serializers.TimeField(required=False)

    def validate_timezone(self, v):
        import zoneinfo
        try:
            zoneinfo.ZoneInfo(v)
        except Exception:
            raise serializers.ValidationError("unknown timezone")
        return v


def _org_out(o):
    return {f: (getattr(o, f).isoformat() if hasattr(getattr(o, f), "isoformat") else getattr(o, f)) for f in POLICY_FIELDS} | \
           {"code": o.code, "policy_version": o.policy_version}


class OrganisationView(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        return Response(_org_out(Organisation.objects.get(pk=scope_for(request).organisation_id)))

    @transaction.atomic
    def patch(self, request):
        scope = scope_for(request)
        _admin(scope)
        s = PolicyIn(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        o = Organisation.objects.select_for_update().get(pk=scope.organisation_id)
        before = _org_out(o)
        for k, v in s.validated_data.items():
            setattr(o, k, v)
        o.policy_version += 1
        o.save()
        audit.record(scope.user_id, "organisation.policy_update", "Organisation", o.id, before, _org_out(o))
        return Response(_org_out(o))


class OrgUnits(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        qs = OrgUnit.objects.filter(organisation_id=scope_for(request).organisation_id).order_by("name")
        return Response([{"id": str(u.id), "name": u.name, "parent_id": str(u.parent_id) if u.parent_id else None, "archived": u.archived} for u in qs])

    @transaction.atomic
    def post(self, request):
        scope = scope_for(request)
        _admin(scope)
        name = str(request.data.get("name", "")).strip()
        if not 2 <= len(name) <= 150:
            raise DomainError("Name must be 2-150 characters.", {"name": ["invalid"]})
        parent = None
        if request.data.get("parent_id"):
            parent = OrgUnit.objects.filter(pk=request.data["parent_id"], organisation_id=scope.organisation_id, archived=False).first()
            if parent is None:
                raise NotFound("Parent not found.")
        try:
            with transaction.atomic():
                u = OrgUnit.objects.create(organisation_id=scope.organisation_id, name=name, parent=parent)
        except IntegrityError:
            raise Conflict("A unit with that name already exists under this parent.")
        audit.record(scope.user_id, "orgunit.create", "OrgUnit", u.id, None, {"name": name})
        return Response({"id": str(u.id), "name": u.name, "parent_id": str(u.parent_id) if u.parent_id else None, "archived": False}, status=201)


class OrgUnitArchive(APIView):
    permission_classes = [HasEmployeeScope]

    @transaction.atomic
    def post(self, request, pk):
        scope = scope_for(request)
        _admin(scope)
        u = OrgUnit.objects.filter(pk=pk, organisation_id=scope.organisation_id).first() if _uuid(pk) else None
        if u is None:
            raise NotFound("Not found.")
        if u.children.filter(archived=False).exists():
            raise Conflict("Archive child units first.")
        u.archived = True
        u.save(update_fields=["archived"])
        audit.record(scope.user_id, "orgunit.archive", "OrgUnit", u.id)
        return Response({"id": str(u.id), "archived": True})


def _uuid(v):
    import uuid
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


# ---------------- roles ----------------
def _grant_out(g, emp):
    return {"id": str(g.id), "employee_id": str(emp.id) if emp else None, "name": emp.name if emp else "", "email": g.user.email,
            "role": g.role, "from": g.effective_from.isoformat(), "to": g.effective_to.isoformat() if g.effective_to else None}


class Roles(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        scope = scope_for(request)
        _admin(scope)
        grants = RoleGrant.objects.active_on(scope.today).filter(user__employee__organisation_id=scope.organisation_id).select_related("user").order_by("role", "user__email")
        emps = {e.user_id: e for e in Employee.objects.filter(user_id__in=[g.user_id for g in grants])}
        return Response([_grant_out(g, emps.get(g.user_id)) for g in grants])

    @transaction.atomic
    def post(self, request):
        scope = scope_for(request)
        _admin(scope)
        role = request.data.get("role")
        if role not in dict(RoleGrant.ROLES):
            raise DomainError("Unknown role.", {"role": ["invalid"]})
        emp = selectors.get_employee(scope, request.data.get("employee_id"))
        if emp.status != Employee.ACTIVE or emp.user_id is None:
            raise DomainError("Employee has no active account.")
        if RoleGrant.objects.active_on(scope.today).filter(user_id=emp.user_id, role=role).exists():
            raise Conflict("Employee already holds this role.")
        g = RoleGrant.objects.create(user_id=emp.user_id, role=role, effective_from=scope.today)
        audit.record(scope.user_id, "role.grant", "RoleGrant", g.id, None, {"employee_id": str(emp.id), "role": role})
        return Response(_grant_out(g, emp), status=201)


class RoleRevoke(APIView):
    permission_classes = [HasEmployeeScope]

    @transaction.atomic
    def post(self, request, pk):
        scope = scope_for(request)
        _admin(scope)
        g = RoleGrant.objects.active_on(scope.today).select_for_update().filter(pk=pk, user__employee__organisation_id=scope.organisation_id).first() if _uuid(pk) else None
        if g is None:
            raise NotFound("Not found.")
        if g.role == RoleGrant.ADMIN:
            if g.user_id == scope.user_id:
                raise Conflict("You cannot revoke your own administrator role.", code="self_revoke")
            if RoleGrant.objects.active_on(scope.today).filter(role=RoleGrant.ADMIN, user__employee__organisation_id=scope.organisation_id).count() <= 1:
                raise Conflict("At least one administrator is required.", code="last_admin")
        before = {"role": g.role, "user_id": str(g.user_id)}
        if g.effective_from >= scope.today:
            g.delete()
        else:
            g.effective_to = scope.today - datetime.timedelta(days=1)
            g.save(update_fields=["effective_to"])
        audit.record(scope.user_id, "role.revoke", "RoleGrant", pk, before, None)
        return Response(status=204)


# ---------------- invites ----------------
class Invite(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        from django.conf import settings
        scope = scope_for(request)
        emp = selectors.get_employee(scope, pk)
        if not (scope.is_admin or selectors.is_direct_report(scope, emp.id)):
            raise Forbidden("You cannot invite this employee.")
        if emp.status != Employee.ACTIVE or emp.user is None:
            raise DomainError("Employee has no active account.")
        link, emailed = send_invite_result(emp.user, emp.name, scope.user_id)
        out = {"sent": emailed, "email": emp.email}
        if scope.is_admin and (settings.DEBUG or not emailed):
            out["link"] = link       # administrators only, and only when the email could not be delivered; the call is audited
            audit.record(scope.user_id, "auth.invite_link_shown", "User", emp.user_id, None, {"email": emp.email})
        return Response(out)


# ---------------- project edit, activities ----------------
class ProjectDetail(APIView):
    permission_classes = [HasEmployeeScope]

    @transaction.atomic
    def patch(self, request, pk):
        from apps.projects.models import Project
        scope = scope_for(request)
        p = Project.objects.select_for_update().filter(pk=pk, organisation_id=scope.organisation_id).first() if _uuid(pk) else None
        if p is None or not (scope.is_admin or p.owner_id == scope.employee_id):
            raise NotFound("Not found.")
        allowed = {"name", "client", "start_date", "end_date", "billable", "budget_minutes", "status"} | ({"owner_id"} if scope.is_admin else set())
        extra = set(request.data) - allowed
        if extra:
            raise Forbidden("Protected or unknown fields: " + ", ".join(sorted(extra)))
        before = {k: str(getattr(p, k)) for k in allowed - {"owner_id"}}
        d = request.data
        if "status" in d and d["status"] not in ("active", "archived"):
            raise DomainError("Invalid status.", {"status": ["invalid"]})
        if "owner_id" in d:
            o = Employee.objects.filter(pk=d["owner_id"], organisation_id=scope.organisation_id, status=Employee.ACTIVE).first()
            if o is None:
                raise DomainError("Owner not found.", {"owner_id": ["invalid"]})
            p.owner = o
        for k in ("name", "client", "billable", "status"):
            if k in d:
                setattr(p, k, d[k])
        for k in ("start_date", "end_date"):
            if k in d:
                setattr(p, k, datetime.date.fromisoformat(d[k]) if d[k] else None)
        if "budget_minutes" in d:
            p.budget_minutes = int(d["budget_minutes"]) if d["budget_minutes"] not in (None, "") else None
        try:
            with transaction.atomic():
                p.save()
        except (IntegrityError, ValueError):
            raise DomainError("Invalid project data (check dates).")
        audit.record(scope.user_id, "project.update", "Project", p.id, before, {k: str(getattr(p, k)) for k in allowed - {"owner_id"}})
        return Response({"id": str(p.id), "code": p.code, "name": p.name, "client": p.client, "owner_id": str(p.owner_id), "status": p.status,
                         "start_date": p.start_date, "end_date": p.end_date, "billable": p.billable, "budget_minutes": p.budget_minutes})


class Activities(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        from apps.projects.models import ActivityType
        qs = ActivityType.objects.filter(organisation_id=scope_for(request).organisation_id).order_by("name")
        return Response([{"id": str(a.id), "code": a.code, "name": a.name, "productive": a.productive, "time_off": a.time_off} for a in qs])


# ---------------- holidays / leave / delegations ----------------
class HolidayDelete(APIView):
    permission_classes = [HasEmployeeScope]

    @transaction.atomic
    def delete(self, request, pk):
        from apps.workcal.models import Holiday
        scope = scope_for(request)
        _admin(scope)
        h = Holiday.objects.filter(pk=pk, organisation_id=scope.organisation_id).first() if _uuid(pk) else None
        if h is None:
            raise NotFound("Not found.")
        from apps.approvals.services import period_locked
        if period_locked(scope.organisation_id, h.date - datetime.timedelta(days=h.date.weekday())):
            raise Conflict("That period is closed.", code="period_locked")
        audit.record(scope.user_id, "holiday.delete", "Holiday", h.id, {"date": h.date, "name": h.name}, None)
        h.delete()
        return Response(status=204)


class LeaveList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        from apps.workcal.models import LeaveRecord
        scope = scope_for(request)
        if not (scope.is_admin or scope.is_manager):
            raise Forbidden("Not allowed.")
        qs = LeaveRecord.objects.filter(employee__in=selectors.employees_for(scope).values("id"), status="approved").select_related("employee")
        if request.query_params.get("employee_id"):
            qs = qs.filter(employee_id=request.query_params["employee_id"]) if _uuid(request.query_params["employee_id"]) else qs.none()
        return Response([{"id": str(r.id), "employee_id": str(r.employee_id), "employee": r.employee.name, "date": r.date.isoformat(),
                          "minutes": r.minutes, "leave_type": r.leave_type, "paid": r.paid} for r in qs.order_by("-date")[:300]])


class LeaveCancel(APIView):
    permission_classes = [HasEmployeeScope]

    @transaction.atomic
    def post(self, request, pk):
        from apps.workcal.models import LeaveRecord
        from apps.timesheets.models import Timesheet
        scope = scope_for(request)
        r = LeaveRecord.objects.select_for_update().filter(pk=pk, employee__in=selectors.employees_for(scope).values("id")).first() if _uuid(pk) else None
        if r is None or not (scope.is_admin or (scope.is_manager and selectors.is_direct_report(scope, r.employee_id))):
            raise NotFound("Not found.")
        week = r.date - datetime.timedelta(days=r.date.weekday())
        if Timesheet.objects.filter(employee_id=r.employee_id, week_start=week, status__in=["approved", "locked"]).exists():
            raise Conflict("That week is approved or locked; a correction request is needed.", code="period_locked")
        r.status, r.revision = "cancelled", r.revision + 1
        r.save(update_fields=["status", "revision"])
        audit.record(scope.user_id, "leave.cancel", "LeaveRecord", r.id, {"date": r.date, "minutes": r.minutes}, None)
        return Response(status=204)


class DelegationList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        from apps.approvals.models import Delegation
        scope = scope_for(request)
        qs = Delegation.objects.filter(manager__organisation_id=scope.organisation_id).select_related("manager", "delegate")
        if not scope.is_admin:
            from django.db.models import Q
            qs = qs.filter(Q(manager_id=scope.employee_id) | Q(delegate_id=scope.employee_id))
        return Response([{"id": str(d.id), "manager": d.manager.name, "delegate": d.delegate.name, "delegate_id": str(d.delegate_id),
                          "start": d.effective.lower.isoformat(), "end_exclusive": d.effective.upper.isoformat() if d.effective.upper else None,
                          "mine": d.manager_id == scope.employee_id} for d in qs.order_by("-id")[:100]])


class PeriodList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        from apps.approvals.models import PeriodLock
        scope = scope_for(request)
        if not (scope.is_admin or scope.is_finance):
            raise Forbidden("Not allowed.")
        weeks = PeriodLock.objects.filter(organisation_id=scope.organisation_id).order_by("-week_start")[:60]
        return Response([{"week_start": w.week_start.isoformat(), "reason": w.reason, "locked_at": w.created_at} for w in weeks])
