from pipes.comments.views import CommentEditBaseView
from pipes.config.models import ConfigRecord


class ConfigCommentEditView(CommentEditBaseView):
    model = ConfigRecord
    template_name = 'comments/_panel.html'
    panel_id = 'comments-panel'
    context_object_name = 'record'
