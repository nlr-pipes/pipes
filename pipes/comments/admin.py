from django.contrib import admin

from pipes.comments.models import Comment


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ['content_object', 'user', 'content', 'created_at', 'is_removed']
    search_fields = ['content']
    readonly_fields = ['content_type', 'object_id', 'created_at', 'user', 'content', 'content_object']
