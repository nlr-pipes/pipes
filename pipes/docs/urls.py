from django.urls import path
from pipes.docs.views.right_sidebar import (
    RightPagesView, RightBindingUpsertView, RightBindingDeleteView,
)

app_name = 'docs'

urlpatterns = [
    path('sidebar/right/pages/', RightPagesView.as_view(), name='right_pages'),
    path('sidebar/right/binding/', RightBindingUpsertView.as_view(), name='right_binding_upsert'),
    path('sidebar/right/binding/<str:view_name>/', RightBindingDeleteView.as_view(), name='right_binding_delete'),
]
