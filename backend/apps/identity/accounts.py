"""Invitation, password reset and password change. Tokens are Django's HMAC reset tokens: single use (they embed the
current password hash), time-limited (PASSWORD_RESET_TIMEOUT), never stored. Responses never reveal whether an email exists."""
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import services as audit
from apps.common.errors import DomainError
from apps.common.permissions import HasEmployeeScope
from apps.common.scope import scope_for

from .models import User
from .views import LoginThrottle


def _link(user, path):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return f"{settings.APP_BASE_URL.rstrip('/')}/{path}?uid={uid}&token={default_token_generator.make_token(user)}"


def send_invite_result(user, employee_name, actor_id=None):
    """Email the set-password link. Returns (link, emailed). A mail failure is logged and audited, never raised."""
    link = _link(user, "set-password")
    try:
        send_mail("Welcome to Samaya - set your password",
                  f"Hello {employee_name},\n\nAn account has been created for you on Samaya.\nSet your password here "
                  f"(link valid for 3 days, single use):\n{link}\n", settings.DEFAULT_FROM_EMAIL, [user.email])
    except Exception:
        import logging
        logging.getLogger(__name__).exception("invitation email could not be sent to %s", user.email)
        audit.record(actor_id, "auth.invite_email_failed", "User", user.id, None, {"email": user.email})
        return link, False
    audit.record(actor_id, "auth.invite_sent", "User", user.id, None, {"email": user.email})
    return link, True


def send_invite(user, employee_name, actor_id=None, raise_on_error=True):
    """Compatibility wrapper. With raise_on_error=True (default) a mail failure raises."""
    link = _link(user, "set-password")
    if raise_on_error:
        send_mail("Welcome to Samaya - set your password",
                  f"Hello {employee_name},\n\nAn account has been created for you on Samaya.\nSet your password here "
                  f"(link valid for 3 days, single use):\n{link}\n", settings.DEFAULT_FROM_EMAIL, [user.email])
        audit.record(actor_id, "auth.invite_sent", "User", user.id, None, {"email": user.email})
        return link
    return send_invite_result(user, employee_name, actor_id)[0]


class Password(serializers.Serializer):
    password = serializers.CharField(max_length=256, trim_whitespace=False)


def _check_policy(pw, user):
    try:
        validate_password(pw, user)
    except ValidationError as e:
        raise DomainError("Password does not meet the policy.", {"password": list(e.messages)})


def _active_employee(user):
    from apps.organisation.models import Employee
    return Employee.objects.filter(user=user, status=Employee.ACTIVE).exists()


class Forgot(APIView):
    authentication_classes, permission_classes, throttle_classes = [], [], [LoginThrottle]

    def post(self, request):
        s = serializers.EmailField().run_validation(request.data.get("email", ""))
        user = User.objects.filter(email__iexact=s, is_active=True).first()
        if user and _active_employee(user):
            send_mail("Samaya password reset", f"Reset your password (link valid for 3 days, single use):\n{_link(user, 'set-password')}\n"
                      "If you did not ask for this, ignore this email.", settings.DEFAULT_FROM_EMAIL, [user.email])
            audit.record(user.id, "auth.reset_requested", "User", user.id)
        return Response({"ok": True})                      # identical response whether or not the account exists


class SetPassword(APIView):
    authentication_classes, permission_classes, throttle_classes = [], [], [LoginThrottle]

    def post(self, request):
        s = Password(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(str(request.data.get("uid", "")))), is_active=True)
        except Exception:
            user = None
        if user is None or not default_token_generator.check_token(user, str(request.data.get("token", ""))):
            raise DomainError("This link is invalid or has expired. Ask for a new one.", code="invalid_token")
        _check_policy(s.validated_data["password"], user)
        user.set_password(s.validated_data["password"])
        user.save(update_fields=["password"])
        audit.record(user.id, "auth.password_set", "User", user.id)
        return Response({"ok": True})


class ChangePassword(APIView):
    permission_classes = [HasEmployeeScope]

    def post(self, request):
        cur = str(request.data.get("current", ""))
        s = Password(data={"password": request.data.get("password", "")})
        s.is_valid(raise_exception=True)
        if not request.user.check_password(cur):
            raise DomainError("Current password is incorrect.", {"current": ["incorrect"]}, code="invalid_credentials")
        _check_policy(s.validated_data["password"], request.user)
        request.user.set_password(s.validated_data["password"])
        request.user.save(update_fields=["password"])
        from django.contrib.auth import update_session_auth_hash
        update_session_auth_hash(request, request.user)       # keep this session, kill others
        audit.record(scope_for(request).user_id, "auth.password_changed", "User", request.user.id)
        return Response({"ok": True})
