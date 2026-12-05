from django.contrib import admin
from .models import RoleGrant, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_superuser")
    exclude = ("password", "user_permissions", "groups")
    readonly_fields = ("last_login", "date_joined")

    def has_module_permission(self, request):
        return request.user.is_superuser
    has_view_permission = has_change_permission = has_add_permission = lambda self, request, obj=None: request.user.is_superuser
    has_delete_permission = lambda self, request, obj=None: False


@admin.register(RoleGrant)
class RoleGrantAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "effective_from", "effective_to")
    def has_module_permission(self, request):
        return request.user.is_superuser
    has_view_permission = has_change_permission = has_add_permission = lambda self, request, obj=None: request.user.is_superuser
    has_delete_permission = lambda self, request, obj=None: False
