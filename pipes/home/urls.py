from django.urls import path

from .views import AssistantTermsView, DatabaseTermsView, HomeView


urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('database-terms/', DatabaseTermsView.as_view(), name='database_terms'),
    path('assistant-terms/', AssistantTermsView.as_view(), name='assistant_terms'),
]
