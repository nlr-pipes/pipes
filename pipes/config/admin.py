from django.contrib import admin

from .models import ConfigRecord


@admin.register(ConfigRecord)
class ConfigRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'format', 'status', 'created_by', 'created_at', 'updated_at')
    list_filter = ('format', 'status')
    search_fields = ('name',)
    ordering = ('-created_at',)
    readonly_fields = ('status', 'created_by', 'created_at', 'updated_at')
