from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.comments.views import CommentAddBaseView
from pipes.config.models import ConfigRecord


def _comments_context(record, user):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    comments = list(
        Comment.objects.filter(
            content_type=ct, object_id=record.pk, is_removed=False
        ).select_related('user').order_by('created_at')
    )
    is_admin = user.is_superuser or user_has_role_on_object(user, record, min_level=5)
    is_contributor = user.is_superuser or user_has_role_on_object(user, record, min_level=2)
    for comment in comments:
        comment.can_edit = comment.user_id == user.id and is_contributor
    return {
        'record': record,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'comments-panel',
        'add_url': reverse('config_comment_add', args=[record.pk]),
        'delete_url_prefix': '/configs/comments/',
        'edit_url_prefix': '/configs/comments/',
    }


class ConfigCommentAddView(CommentAddBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
    add_url_name = 'config_comment_add'
    delete_url_prefix = '/configs/comments/'
    edit_url_prefix = '/configs/comments/'
