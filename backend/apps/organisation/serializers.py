from rest_framework import serializers

from .models import Employee


class EmployeeOut(serializers.ModelSerializer):
    manager_id = serializers.SerializerMethodField()
    org_unit = serializers.SerializerMethodField()
    designation = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ["id", "number", "email", "name", "joining_date", "contract_end_date", "employment_type",
                  "weekly_minutes", "status", "manager_id", "org_unit", "designation"]  # explicit allowlist; no cost fields

    def get_manager_id(self, e):
        cur = getattr(e, "current_reporting", [])
        return str(cur[0].manager_id) if cur else None

    def get_org_unit(self, e):
        cur = getattr(e, "current_history", [])
        return {"id": str(cur[0].org_unit_id), "name": cur[0].org_unit.name} if cur else None

    def get_designation(self, e):
        cur = getattr(e, "current_history", [])
        return cur[0].designation if cur else None


class EmployeeCreateIn(serializers.Serializer):
    number = serializers.CharField(max_length=40)
    email = serializers.EmailField(max_length=254)
    name = serializers.CharField(max_length=200)
    joining_date = serializers.DateField()
    contract_end_date = serializers.DateField(required=False, allow_null=True)
    employment_type = serializers.ChoiceField(choices=[c[0] for c in Employee.TYPES])
    weekly_minutes = serializers.IntegerField(min_value=0, max_value=10080, required=False)
    designation = serializers.CharField(max_length=150)
    org_unit_id = serializers.UUIDField(required=False)   # admin: any unit; manager: own subtree only
    manager_id = serializers.UUIDField(required=False)    # honoured for admins only


class EmployeeUpdateIn(serializers.Serializer):
    number = serializers.CharField(max_length=40, required=False)
    name = serializers.CharField(max_length=200, required=False)
    employment_type = serializers.ChoiceField(choices=[c[0] for c in Employee.TYPES], required=False)
    weekly_minutes = serializers.IntegerField(min_value=0, max_value=10080, required=False)
    contract_end_date = serializers.DateField(required=False, allow_null=True)

    def to_internal_value(self, data):
        extra = set(data) - set(self.fields)
        if extra:  # reject unknown/protected fields loudly instead of silently dropping them
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("Protected or unknown fields: " + ", ".join(sorted(extra)))
        return super().to_internal_value(data)


class TransferIn(serializers.Serializer):
    manager_id = serializers.UUIDField()
    effective = serializers.DateField()
