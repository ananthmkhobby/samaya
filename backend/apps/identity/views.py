import time

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.middleware.csrf import get_token
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView
from rest_framework import serializers

from apps.common.errors import DomainError
from apps.common.scope import build_scope


class LoginThrottle(AnonRateThrottle):
    scope = "login"


class LoginIn(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=256, trim_whitespace=False)


def _fail_key(email, ip):
    return f"loginfail:{email.lower()}:{ip}"


class Csrf(APIView):
    authentication_classes = []
    permission_classes = []
    throttle_classes = []

    def get(self, request):
        return Response({"csrfToken": get_token(request)})


class Login(APIView):
    authentication_classes = []   # CSRF still enforced by CsrfViewMiddleware
    permission_classes = []
    throttle_classes = [LoginThrottle]

    def post(self, request):
        s = LoginIn(data=request.data)
        s.is_valid(raise_exception=True)
        email, pw = s.validated_data["email"].lower(), s.validated_data["password"]
        ip = request.META.get("REMOTE_ADDR", "")
        key = _fail_key(email, ip)
        if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
            raise DomainError("Invalid credentials.", code="invalid_credentials")  # same message while locked
        user = authenticate(request, username=email, password=pw)
        if user is None:
            try:
                cache.incr(key)
            except ValueError:
                cache.set(key, 1, settings.LOGIN_LOCKOUT_SECONDS)
            raise DomainError("Invalid credentials.", code="invalid_credentials")
        cache.delete(key)
        request.session.flush()  # new session id on login (fixation)
        login(request, user)
        request.session["login_at"] = time.time()
        return Response({"ok": True})


class Logout(APIView):
    def post(self, request):
        logout(request)
        return Response(status=204)


class Me(APIView):
    def get(self, request):
        scope = build_scope(request.user)
        from apps.organisation.models import Employee
        name = Employee.objects.filter(pk=scope.employee_id).values_list("name", flat=True).first() if scope.employee_id else None
        return Response({"user_id": str(request.user.id), "email": request.user.email, "name": name,
                         "employee_id": str(scope.employee_id) if scope.employee_id else None,
                         "roles": sorted(scope.roles)})
