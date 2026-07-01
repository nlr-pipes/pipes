from django.views import View

from .CatalogView import CatalogView
from .CatalogListView import CatalogListView
from .CatalogCreateView import CatalogCreateView
from .CatalogModelListView import CatalogModelListView
from .CatalogModelDetailView import CatalogModelDetailView
from .CatalogModelDeleteView import CatalogModelDeleteView
from .CatalogDatasetListView import CatalogDatasetListView
from .CatalogDatasetDetailView import CatalogDatasetDetailView
from .CatalogDatasetDeleteView import CatalogDatasetDeleteView

from .CatalogAccessGroupAddView import CatalogAccessGroupAddView
from .CatalogAccessGroupRevokeView import CatalogAccessGroupRevokeView
from .CatalogDetailView import CatalogDetailView

# Stubs — implemented in later tasks
class CatalogUpdateView(View):
    pass
