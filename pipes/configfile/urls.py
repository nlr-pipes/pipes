from django.urls import path

from .apis import ConfigFileCreateAPI, ConfigFileValidateAPI
from .views import ConfigFileCreateView


apipatterns = [
    path('api/configfile/create', ConfigFileCreateAPI.as_view(), name='configfile_create_api'),
    path('api/configfile/validate/', ConfigFileValidateAPI.as_view(), name='configfile_validate_api'),
]

urlpatterns = [
    path('workspace/configfile/create/', ConfigFileCreateView.as_view(), name='configfile_create'),
] + apipatterns
