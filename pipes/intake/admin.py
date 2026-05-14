from django.contrib import admin
from .models import IntakeRecord


@admin.register(IntakeRecord)
class IntakeRecordAdmin(admin.ModelAdmin):
    list_display = ('id', 'source_content_type', 'source_object_id', 'target_content_type', 'target_object_id', 'created_at', 'created_by')
    list_filter = ('source_content_type', 'target_content_type')
