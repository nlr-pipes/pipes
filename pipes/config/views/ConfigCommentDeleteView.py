from pipes.comments.views import CommentDeleteBaseView
from pipes.config.models import ConfigRecord


class ConfigCommentDeleteView(CommentDeleteBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
