from django.shortcuts import get_object_or_404

from pipes.catalog.models import Catalog
from pipes.catalog.helpers.utils import get_visible_catalogs
from pipes.comments.views import CommentDeleteBaseView


class CatalogCommentDeleteView(CommentDeleteBaseView):
    model = Catalog
    template_name = 'comments/_panel.html'
    panel_id = 'catalog-comments-panel'
    context_object_name = 'catalog'
    add_url_name = 'catalog_comment_add'
    delete_url_prefix = '/catalogs/comments/'
    edit_url_prefix = '/catalogs/comments/'

    def get_target(self, request, pk):
        return get_object_or_404(get_visible_catalogs(request.user), pk=pk)
