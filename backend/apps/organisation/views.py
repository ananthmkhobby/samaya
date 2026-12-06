from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.idempotency import idempotent
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from . import selectors, services
from .serializers import EmployeeCreateIn, EmployeeOut, EmployeeUpdateIn, TransferIn


class EmployeeList(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request):
        from apps.common.pagination import StandardPagination
        pager = StandardPagination()
        page = pager.paginate_queryset(selectors.employees_for(scope_for(request)), request)
        return pager.get_paginated_response(EmployeeOut(page, many=True).data)

    @idempotent
    def post(self, request):
        s = EmployeeCreateIn(data=request.data)
        s.is_valid(raise_exception=True)
        emp = services.create_employee(scope_for(request), dict(s.validated_data))
        emp = selectors.get_employee(scope_for(request), emp.id)
        return Response(EmployeeOut(emp).data, status=201)


class EmployeeDetail(APIView):
    permission_classes = [HasEmployeeScope]

    def get(self, request, pk):
        return Response(EmployeeOut(selectors.get_employee(scope_for(request), pk)).data)

    def patch(self, request, pk):
        scope = scope_for(request)
        emp = selectors.get_employee(scope, pk)
        s = EmployeeUpdateIn(data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        services.update_employee(scope, emp, dict(s.validated_data))
        return Response(EmployeeOut(selectors.get_employee(scope, pk)).data)


class EmployeeDeactivate(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        scope = scope_for(request)
        services.deactivate_employee(scope, selectors.get_employee(scope, pk))
        return Response(EmployeeOut(selectors.get_employee(scope, pk)).data)


class EmployeeReactivate(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        scope = scope_for(request)
        services.reactivate_employee(scope, selectors.get_employee(scope, pk))
        return Response(EmployeeOut(selectors.get_employee(scope, pk)).data)


class EmployeeTransfer(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request, pk):
        scope = scope_for(request)
        s = TransferIn(data=request.data)
        s.is_valid(raise_exception=True)
        services.transfer_manager(scope, selectors.get_employee(scope, pk), s.validated_data["manager_id"],
                                  s.validated_data["effective"])
        return Response(EmployeeOut(selectors.get_employee(scope, pk)).data)
