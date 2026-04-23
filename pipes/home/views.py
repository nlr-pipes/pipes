
from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context = self.get_layout_context(context)
        return context

    def get_layout_context(self, context):
        context['left_sidebar_collapsed'] = True
        context['left_sidebar_toggle_icon_hidden'] = True

        context['right_sidebar_expanded'] = False
        context['right_sidebar_toggle_icon_hidden'] = True
        return context
