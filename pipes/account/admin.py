from django.contrib import admin

from .models import Account, Organization


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'normalized_name', 'domain')
    search_fields = ('name', 'normalized_name', 'domain')
    ordering = ('name',)
    readonly_fields = ('public_id', 'created_at', 'updated_at')


@admin.register(Account)
class AccountAdmin(admin.ModelAdmin):
    list_display = ('user', 'organization')
    search_fields = ('user__username', 'user__email', 'organization__name')
    ordering = ('user__username',)
    readonly_fields = ('public_id', 'created_at', 'updated_at')
