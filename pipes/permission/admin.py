from django.contrib import admin

from .models import AccessRole, AccessGroup, GroupMembership, GroupBinding


@admin.register(AccessRole)
class AccessRoleAdmin(admin.ModelAdmin):
    list_display = ('name', 'level', 'description')
    search_fields = ('name',)
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(AccessGroup)
class AccessGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'description')
    search_fields = ('name',)
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(GroupMembership)
class GroupMembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'group', 'role')
    search_fields = ('user__username', 'group__name')
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(GroupBinding)
class GroupBindingAdmin(admin.ModelAdmin):
    list_display = ('group', 'content_type', 'object_id', 'target')
    search_fields = ('group__name', 'target__name')
    readonly_fields = ('public_id', 'created_at', 'updated_at')
