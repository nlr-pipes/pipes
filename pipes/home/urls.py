from django.urls import path

from .views import AssistantTermsView, HomeView, PlatformTermsView, PublicationDisclaimerView


urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('platform-terms/', PlatformTermsView.as_view(), name='platform_terms'),
    path('assistant-terms/', AssistantTermsView.as_view(), name='assistant_terms'),
    path('publication-disclaimers/', PublicationDisclaimerView.as_view(), name='publication_disclaimers'),
]
