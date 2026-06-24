from django.db.models import Q

from pipes.catalog.models import CatalogItem


def get_visible_catalog_entries(user, kind):
    """Return CatalogItem queryset visible to user for the given entity kind.

    NOTE: Visibility is now determined at the Catalog level (Catalog.is_public).
    This function is a compatibility shim that returns all CatalogItems for the
    given kind. Full visibility logic will be rewritten in Task 2.
    """
    qs = CatalogItem.objects.filter(entity__kind=kind)

    if not user.is_authenticated:
        # Unauthenticated users see items that belong to any public Catalog
        return qs.filter(catalogs__is_public=True).distinct()

    if user.is_superuser:
        return qs

    # Authenticated non-superusers: items in public catalogs OR catalogs
    # they have access to (full RBAC wired in Task 2)
    return qs.filter(catalogs__is_public=True).distinct()
