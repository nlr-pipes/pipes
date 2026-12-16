from django.urls import path
from pipes.docs.views.right_sidebar import (
    RightPagesView, RightBindingUpsertView, RightBindingDeleteView,
)
from pipes.docs.views.left_sidebar import (
    LeftPagesView, LeftItemCreateView, LeftItemReorderView, LeftItemDeleteView,
)

from pipes.docs.views.search import DocsSearchView

app_name = 'docs'

urlpatterns = [
    path('search/', DocsSearchView.as_view(), name='search'),
    # Right sidebar
    path('sidebar/right/pages/', RightPagesView.as_view(), name='right_pages'),
    path('sidebar/right/binding/', RightBindingUpsertView.as_view(), name='right_binding_upsert'),
    path('sidebar/right/binding/<path:view_name>/', RightBindingDeleteView.as_view(), name='right_binding_delete'),
    # Left sidebar
    path('sidebar/left/pages/', LeftPagesView.as_view(), name='left_pages'),
    path('sidebar/left/items/', LeftItemCreateView.as_view(), name='left_item_create'),
    path('sidebar/left/items/reorder/', LeftItemReorderView.as_view(), name='left_item_reorder'),
    path('sidebar/left/items/<int:item_id>/', LeftItemDeleteView.as_view(), name='left_item_delete'),
]
