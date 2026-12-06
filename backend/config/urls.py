from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.http import require_GET

from apps.identity import views as idv
from apps.allocations import views as alv
from apps.approvals import views as apv
from apps.assistant import views as asv
from apps.notifications import views as ntv
from apps.organisation import views as orgv
from apps.projects import views as pjv
from apps.reports import views as rpv
from apps.timesheets import views as tsv
from apps.workcal import views as wcv


@require_GET
def live(request):
    return JsonResponse({"status": "ok"})


@require_GET
def ready(request):
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
        from django.db.migrations.executor import MigrationExecutor
        if MigrationExecutor(connection).migration_plan(MigrationExecutor(connection).loader.graph.leaf_nodes()):
            return JsonResponse({"status": "migrations_pending"}, status=503)
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


from apps.identity import accounts as acc
from apps.organisation import admin_views as adm


class DelegationsAll(apv.Delegations):
    get = adm.DelegationList.get


class LeaveAll(wcv.LeaveRecords):
    get = adm.LeaveList.get


api = [
    path("auth/forgot/", acc.Forgot.as_view()),
    path("auth/set-password/", acc.SetPassword.as_view()),
    path("auth/change-password/", acc.ChangePassword.as_view()),
    path("organisation/", adm.OrganisationView.as_view()),
    path("org-units/", adm.OrgUnits.as_view()),
    path("org-units/<str:pk>/archive/", adm.OrgUnitArchive.as_view()),
    path("admin-api/roles/", adm.Roles.as_view()),
    path("admin-api/roles/<str:pk>/revoke/", adm.RoleRevoke.as_view()),
    path("employees/<str:pk>/invite/", adm.Invite.as_view()),
    path("projects/<str:pk>/", adm.ProjectDetail.as_view()),
    path("activities/", adm.Activities.as_view()),
    path("holidays/<str:pk>/", adm.HolidayDelete.as_view()),
    path("leave-records/<str:pk>/cancel/", adm.LeaveCancel.as_view()),
    path("periods/", adm.PeriodList.as_view()),

    path("auth/csrf/", idv.Csrf.as_view()),
    path("auth/login/", idv.Login.as_view()),
    path("auth/logout/", idv.Logout.as_view()),
    path("auth/me/", idv.Me.as_view()),
    path("employees/", orgv.EmployeeList.as_view()),
    path("employees/<str:pk>/", orgv.EmployeeDetail.as_view()),
    path("employees/<str:pk>/deactivate/", orgv.EmployeeDeactivate.as_view()),
    path("employees/<str:pk>/reactivate/", orgv.EmployeeReactivate.as_view()),
    path("employees/<str:pk>/transfer/", orgv.EmployeeTransfer.as_view()),
    path("projects/", pjv.ProjectList.as_view()),
    path("projects/<str:pk>/tasks/", pjv.ProjectTasks.as_view()),
    path("tasks/adhoc/", pjv.AdhocTask.as_view()),
    path("allocations/", alv.AllocationList.as_view()),
    path("allocations/<str:pk>/end/", alv.AllocationEnd.as_view()),
    path("holidays/", wcv.Holidays.as_view()),
    path("leave-records/", LeaveAll.as_view()),
    path("timesheets/", tsv.TimesheetList.as_view()),
    path("timesheets/<str:pk>/", tsv.TimesheetDetail.as_view()),
    path("timesheets/<str:pk>/entries/", tsv.TimesheetEntries.as_view()),
    path("timesheets/<str:pk>/submit/", apv.Submit.as_view()),
    path("timesheets/<str:pk>/recall/", apv.Recall.as_view()),
    path("timesheets/<str:pk>/approve/", apv.Approve.as_view()),
    path("timesheets/<str:pk>/return/", apv.Return.as_view()),
    path("timesheets/<str:pk>/reopen/", apv.Reopen.as_view()),
    path("timesheets/<str:pk>/revisions/", apv.Revisions.as_view()),
    path("approvals/", apv.Pending.as_view()),
    path("approvals/bulk-approve/", apv.BulkApprove.as_view()),
    path("periods/<str:week_start>/<str:action>/", apv.PeriodLockView.as_view()),
    path("delegations/", DelegationsAll.as_view()),
    path("notifications/", ntv.Inbox.as_view()),
    path("notifications/<str:pk>/read/", ntv.MarkRead.as_view()),
    path("reminders/", ntv.Reminders.as_view()),
    path("reports/effort/", rpv.Effort.as_view()),
    path("reports/utilisation/", rpv.Utilisation.as_view()),
    path("reports/compliance/", rpv.Compliance.as_view()),
    path("reports/allocations/", rpv.AllocationsReport.as_view()),
    path("reports/my-projects/", rpv.MyProjects.as_view()),
    path("reports/project-effort/", rpv.ProjectEffort.as_view()),
    path("exports/", rpv.Exports.as_view()),
    path("exports/<str:pk>/download/", rpv.ExportDownload.as_view()),
    path("audit/", rpv.AuditList.as_view()),
    path("audit/verify/", rpv.AuditVerify.as_view()),
    path("assistant/conversations/", asv.Conversations.as_view()),
    path("assistant/conversations/<str:pk>/", asv.ConversationDetail.as_view()),
    path("assistant/conversations/<str:pk>/messages/", asv.Messages.as_view()),
    path("assistant/actions/<str:pk>/", asv.ActionDetail.as_view()),
    path("assistant/actions/<str:pk>/confirm/", asv.ActionConfirm.as_view()),
    path("assistant/actions/<str:pk>/cancel/", asv.ActionCancel.as_view()),
]
urlpatterns = [
    path("health/live", live), path("health/ready", ready),
    path("admin/", admin.site.urls),
    *[path("api/v1/" + str(p.pattern), p.callback) for p in api],
]
