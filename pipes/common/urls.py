from django.urls import path

from pipes.common.views import LogoFileView

urlpatterns = [
    path('logos/<path:name>', LogoFileView.as_view(), name='logo_file'),
]
