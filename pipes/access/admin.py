from django.contrib import admin

from .models import AccessRole, AccessGroup, GroupResourceBinding, UserResourceBinding


@admin.register(AccessRole)
class AccessRoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'level', 'description')
    search_fields = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(AccessGroup)
class AccessGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'description', 'created_by')
    search_fields = ('name',)
    filter_horizontal = ('users',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(GroupResourceBinding)
class GroupResourceBindingAdmin(admin.ModelAdmin):
    list_display = ('group', 'content_type', 'object_id', 'role')
    search_fields = ('group__name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(UserResourceBinding)
class UserResourceBindingAdmin(admin.ModelAdmin):
    list_display = ('user', 'content_type', 'object_id', 'role')
    search_fields = ('user__username',)
    readonly_fields = ('created_at', 'updated_at')
