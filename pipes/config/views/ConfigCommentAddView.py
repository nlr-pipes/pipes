from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord


def _comments_context(record, user):
    ct = ContentType.objects.get_for_model(ConfigRecord)
    comments = Comment.objects.filter(
        content_type=ct, object_id=record.pk, is_removed=False
    ).select_related('user').order_by('created_at')
    is_admin = user.is_superuser or user_has_role_on_object(user, record, min_level=4)
    is_contributor = user.is_superuser or user_has_role_on_object(user, record, min_level=2)
    return {'record': record, 'comments': comments, 'is_admin': is_admin, 'is_contributor': is_contributor}


class ConfigCommentAddView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        record = get_object_or_404(ConfigRecord, pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, record, min_level=2):
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if len(content) > 2000:
            ctx = _comments_context(record, request.user)
            ctx['comment_error'] = f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.'
            ctx['comment_draft'] = content
            return render(request, 'partials/_comments_panel.html', ctx)
        if content:
            ct = ContentType.objects.get_for_model(ConfigRecord)
            Comment.objects.create(
                content=content,
                user=request.user,
                content_type=ct,
                object_id=record.pk,
            )
        ctx = _comments_context(record, request.user)
        return render(request, 'partials/_comments_panel.html', ctx)
