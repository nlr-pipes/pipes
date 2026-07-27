from django.views.generic import TemplateView


class RegisterConfirmView(TemplateView):
    template_name = "register-confirm.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["left_sidebar_toggle_icon_hidden"] = True
        context["left_sidebar_collapsed"] = True
        context["right_sidebar_toggle_icon_hidden"] = True
        context["right_sidebar_expanded"] = False
        return context
