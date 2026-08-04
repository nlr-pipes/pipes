from django.contrib import admin

from pipes.comments.models import Comment


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ['content_object', 'user', 'content', 'created_at', 'updated_at', 'is_removed']
    readonly_fields = ['content_type', 'object_id', 'created_at', 'updated_at', 'user', 'content', 'content_object']
