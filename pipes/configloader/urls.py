from django.urls import path

from .apis import ConfigFileCreateAPI, ConfigFileValidateAPI, ConfigSubmitAPI, ConfigValidateAPI
from .views import ConfigFileCreateView

apipatterns = [
    path('api/config/create/', ConfigFileCreateAPI.as_view(), name='configfile_create_api'),
    path('api/config/validate/', ConfigValidateAPI.as_view(), name='config_validate_api'),
    path('api/config/submit/', ConfigSubmitAPI.as_view(), name='config_submit_api'),
]

urlpatterns = [
    path('workspace/config/create/', ConfigFileCreateView.as_view(), name='configfile_create'),
] + apipatterns
