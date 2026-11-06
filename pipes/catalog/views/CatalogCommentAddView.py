from django.contrib.contenttypes.models import ContentType
from django.shortcuts import get_object_or_404
from django.urls import reverse

from pipes.access.utils import user_has_role_on_object
from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.comments.models import Comment
from pipes.comments.views import CommentAddBaseView


def _catalog_comments_context(catalog, user):
    ct = ContentType.objects.get_for_model(Catalog)
    comments = list(
        Comment.objects.filter(
            content_type=ct, object_id=catalog.pk, is_removed=False
        ).select_related('user').order_by('created_at')
    )
    is_admin = user.is_superuser or user_has_role_on_object(user, catalog, min_level=5)
    is_contributor = user.is_superuser or user_has_role_on_object(user, catalog, min_level=2)
    for comment in comments:
        comment.can_edit = comment.user_id == user.id and is_contributor
    return {
        'catalog': catalog,
        'comments': comments,
        'is_admin': is_admin,
        'is_contributor': is_contributor,
        'panel_id': 'catalog-comments-panel',
        'add_url': reverse('catalog_comment_add', args=[catalog.pk]),
        'delete_url_prefix': '/catalogs/comments/',
        'edit_url_prefix': '/catalogs/comments/',
    }


class CatalogCommentAddView(CommentAddBaseView):
    model = Catalog
    template_name = 'comments/_panel.html'
    panel_id = 'catalog-comments-panel'
    context_object_name = 'catalog'
    add_url_name = 'catalog_comment_add'
    delete_url_prefix = '/catalogs/comments/'
    edit_url_prefix = '/catalogs/comments/'

    def get_target(self, request, pk):
        return get_object_or_404(get_visible_catalogs(request.user), pk=pk)
