from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.idempotency import idempotent
from apps.common.pagination import StandardPagination
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import selectors, services
from .models import Project, Task


class ProjectOut(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["id", "code", "name", "client", "owner_id", "start_date", "end_date", "status", "billable", "budget_minutes"]


class TaskOut(serializers.ModelSerializer):
    class Meta:
        model = Task
        fields = ["id", "project_id", "name", "owner_id", "estimate_minutes", "start_date", "end_date", "status", "adhoc"]


class ProjectIn(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    name = serializers.CharField(max_length=200)
    client = serializers.CharField(max_length=200, required=False, allow_blank=True)
    owner_id = serializers.UUIDField(required=False)   # administrators only; others own what they create
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    billable = serializers.BooleanField(required=False)
    budget_minutes = serializers.IntegerField(min_value=0, required=False, allow_null=True)


class TaskIn(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    owner_id = serializers.UUIDField(required=False, allow_null=True)
    estimate_minutes = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)


class AdhocIn(serializers.Serializer):
    project_id = serializers.UUIDField()
    name = serializers.CharField(max_length=200, min_length=2)


class ProjectList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        p = StandardPagination()
        page = p.paginate_queryset(selectors.projects_for(scope_for(request)), request)
        return p.get_paginated_response(ProjectOut(page, many=True).data)

    @idempotent
    def post(self, request):
        s = ProjectIn(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(ProjectOut(services.create_project(scope_for(request), dict(s.validated_data))).data, status=201)


class ProjectTasks(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        scope = scope_for(request)
        project = selectors.get_project(scope, pk)
        qs = Task.objects.filter(project=project, status=Task.ACTIVE)
        if not scope.is_admin and project.owner_id != scope.employee_id:
            qs = qs.filter(adhoc=False) | qs.filter(adhoc=True, created_by_id=scope.employee_id)  # others' ad hoc tasks stay private
        return Response(TaskOut(qs.order_by("name")[:500], many=True).data)

    def post(self, request, pk):
        scope = scope_for(request)
        project = selectors.get_project(scope, pk)
        s = TaskIn(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(TaskOut(services.create_task(scope, project, dict(s.validated_data))).data, status=201)


class AdhocTask(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request):
        s = AdhocIn(data=request.data)
        s.is_valid(raise_exception=True)
        t = services.create_adhoc_task(scope_for(request), s.validated_data["project_id"], s.validated_data["name"])
        return Response(TaskOut(t).data, status=201)
