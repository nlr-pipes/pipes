from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment
from pipes.config.models import ConfigRecord
from pipes.config.views.ConfigCommentAddView import _comments_context


class ConfigCommentDeleteView(LoginRequiredMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        comment = get_object_or_404(Comment, pk=comment_pk, is_removed=False)
        record = get_object_or_404(ConfigRecord, pk=comment.object_id)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, record, min_level=4)
        if comment.user != request.user and not is_admin:
            return HttpResponseForbidden()
        comment.is_removed = True
        comment.save(update_fields=['is_removed'])
        ctx = _comments_context(record, request.user)
        return render(request, 'partials/_comments_panel.html', ctx)
