from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.comments.models import Comment


class CommentPanelMixin:
    model = None           # e.g. ConfigRecord
    template_name = None   # e.g. 'comments/_panel.html'
    panel_id = None        # e.g. 'comments-panel'
    context_object_name = None  # e.g. 'record'
    add_url_name = None    # e.g. 'catalog_comment_add' — used to build add_url in panel context
    delete_url_prefix = None   # e.g. '/catalogs/comments/' — passed to panel template
    edit_url_prefix = None     # e.g. '/catalogs/comments/' — passed to panel template

    def get_target(self, request, pk):
        return get_object_or_404(self.model, pk=pk)

    def get_extra_context(self):
        return {}

    def build_panel_context(self, request, target):
        ct = ContentType.objects.get_for_model(self.model)
        comments = list(
            Comment.objects.filter(
                content_type=ct, object_id=target.pk, is_removed=False
            ).select_related('user').order_by('created_at')
        )
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=4)
        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=2)
        # Annotate can_edit per comment
        for comment in comments:
            comment.can_edit = (
                comment.user_id == request.user.id
                and is_contributor
            )
        from django.urls import reverse as _reverse
        ctx = {
            self.context_object_name: target,
            'comments': comments,
            'is_admin': is_admin,
            'is_contributor': is_contributor,
            'panel_id': self.panel_id,
        }
        if self.add_url_name:
            ctx['add_url'] = _reverse(self.add_url_name, args=[target.pk])
        if self.delete_url_prefix is not None:
            ctx['delete_url_prefix'] = self.delete_url_prefix
        if self.edit_url_prefix is not None:
            ctx['edit_url_prefix'] = self.edit_url_prefix
        ctx.update(self.get_extra_context())
        return ctx

    def render_panel(self, request, target, extra=None):
        ctx = self.build_panel_context(request, target)
        if extra:
            ctx.update(extra)
        return render(request, self.template_name, ctx)


class CommentAddBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        target = self.get_target(request, pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, target, min_level=2):
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if len(content) > 2000:
            return self.render_panel(request, target, {
                'comment_error': f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.',
                'comment_draft': content,
            })
        if content:
            ct = ContentType.objects.get_for_model(self.model)
            Comment.objects.create(
                content=content,
                user=request.user,
                content_type=ct,
                object_id=target.pk,
            )
        return self.render_panel(request, target)


class CommentEditBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        ct = ContentType.objects.get_for_model(self.model)
        comment = get_object_or_404(Comment, pk=comment_pk, content_type=ct, is_removed=False)
        # Resolve target via content_type-safe lookup
        target = self.get_target(request, comment.object_id)
        is_contributor = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=2)
        if comment.user_id != request.user.id or not is_contributor:
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if not content:
            return self.render_panel(request, target, {
                'comment_error': 'Comment cannot be empty.',
                'edit_draft': content,
                'editing_pk': int(comment_pk),
            })
        if len(content) > 2000:
            return self.render_panel(request, target, {
                'comment_error': f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.',
                'edit_draft': content,
                'editing_pk': int(comment_pk),
            })
        if content != comment.content:
            comment.content = content
            comment.updated_at = timezone.now()
            comment.save(update_fields=['content', 'updated_at'])
        return self.render_panel(request, target)


class CommentDeleteBaseView(LoginRequiredMixin, CommentPanelMixin, View):

    def post(self, request, comment_pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        ct = ContentType.objects.get_for_model(self.model)
        comment = get_object_or_404(Comment, pk=comment_pk, content_type=ct, is_removed=False)
        target = self.get_target(request, comment.object_id)
        is_admin = request.user.is_superuser or user_has_role_on_object(request.user, target, min_level=4)
        if comment.user != request.user and not is_admin:
            return HttpResponseForbidden()
        comment.is_removed = True
        comment.save(update_fields=['is_removed'])
        return self.render_panel(request, target)
