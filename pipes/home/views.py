from django.shortcuts import redirect
from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = "home.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect('project_space')
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['left_sidebar_hidden'] = True
        context['right_sidebar_hidden'] = True
        return context


class PlatformTermsView(TemplateView):
    template_name = "platform-terms.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['left_sidebar_hidden'] = True
        context['right_sidebar_hidden'] = True
        return context


class AssistantTermsView(TemplateView):
    template_name = "assistant-terms.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['left_sidebar_hidden'] = True
        context['right_sidebar_hidden'] = True
        return context


class PublicationDisclaimerView(TemplateView):
    template_name = "publication-disclaimers.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['left_sidebar_hidden'] = True
        context['right_sidebar_hidden'] = True
        return context
