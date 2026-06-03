from django.contrib import admin

from .models import UserProfile, Organization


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
