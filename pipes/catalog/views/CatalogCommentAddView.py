from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.contenttypes.models import ContentType
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.views import View

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.utils import get_visible_catalogs
from pipes.comments.models import Comment


def _catalog_comments_context(catalog, user):
    ct = ContentType.objects.get_for_model(Catalog)
    comments = Comment.objects.filter(
        content_type=ct, object_id=catalog.pk, is_removed=False
    ).select_related('user').order_by('created_at')
    is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=4)
    is_contributor = user.is_superuser or user_has_role_on_object(user, catalog, min_level=2)
    return {'catalog': catalog, 'comments': comments, 'is_admin': is_admin, 'is_contributor': is_contributor}


class CatalogCommentAddView(LoginRequiredMixin, View):

    def post(self, request, pk, *args, **kwargs):
        if not request.headers.get('HX-Request'):
            return HttpResponseBadRequest()
        catalog = get_object_or_404(get_visible_catalogs(request.user), pk=pk)
        if not request.user.is_superuser and not user_has_role_on_object(request.user, catalog, min_level=2):
            return HttpResponseForbidden()
        content = request.POST.get('comment_content', '').strip()
        if len(content) > 2000:
            ctx = _catalog_comments_context(catalog, request.user)
            ctx['comment_error'] = f'Comment is too long ({len(content)} / 2000 characters). Please shorten it.'
            ctx['comment_draft'] = content
            return render(request, 'partials/_catalog_comments_panel.html', ctx)
        if content:
            ct = ContentType.objects.get_for_model(Catalog)
            Comment.objects.create(
                content=content,
                user=request.user,
                content_type=ct,
                object_id=catalog.pk,
            )
        ctx = _catalog_comments_context(catalog, request.user)
        return render(request, 'partials/_catalog_comments_panel.html', ctx)
