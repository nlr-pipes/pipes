from django.views import View

from .CatalogView import CatalogView
from .CatalogListView import CatalogListView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
from .CatalogModelDeleteView import CatalogModelDeleteView
from .CatalogDatasetListView import CatalogDatasetListView
from .CatalogDatasetDetailView import CatalogDatasetDetailView
from .CatalogDatasetDeleteView import CatalogDatasetDeleteView

# Stubs — implemented in later tasks
class CatalogCreateView(View):
    pass
class CatalogDetailView(View):
    pass
class CatalogUpdateView(View):
    pass
class CatalogAccessGroupAddView(View):
    pass
class CatalogAccessGroupRevokeView(View):
    pass
