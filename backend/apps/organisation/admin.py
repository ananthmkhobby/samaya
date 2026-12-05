from django.contrib import admin
from .models import Employee, Organisation, OrgUnit


class SuperuserOnly(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser
    has_view_permission = has_change_permission = has_add_permission = lambda self, request, obj=None: request.user.is_superuser
    has_delete_permission = lambda self, request, obj=None: False  # deactivate, never delete


admin.site.register(Organisation, SuperuserOnly)
admin.site.register(OrgUnit, SuperuserOnly)
admin.site.register(Employee, SuperuserOnly)
