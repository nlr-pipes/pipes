from django.contrib import admin

from .models import APIKeyModel, Organization, UserProfile


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'normalized_name', 'domain')
    search_fields = ('name', 'normalized_name', 'domain')
    ordering = ('name',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'organization')
    search_fields = ('user__username', 'user__email', 'organization__name')
    ordering = ('user__username',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(APIKeyModel)
class APIKeyAdmin(admin.ModelAdmin):
    list_display = ('user', 'prefix', 'created_at', 'last_used_at')
    search_fields = ('user__username', 'user__email', 'prefix')
    ordering = ('user__username',)
    readonly_fields = ('user', 'prefix', 'key_hash', 'created_at', 'last_used_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
