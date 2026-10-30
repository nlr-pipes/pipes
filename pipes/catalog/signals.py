from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_save, m2m_changed
from django.dispatch import receiver

from pipes.catalog.models import Catalog


@receiver(post_save, sender=Catalog)
def bind_catalog_creator(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    from pipes.access.models import AccessRole, UserResourceBinding
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(Catalog)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )


@receiver(m2m_changed, sender=Catalog.items.through)
def seed_curation_item_on_catalog_items_add(sender, instance, action, pk_set, **kwargs):
    """Ensure every (catalog, item) pair added to Catalog.items gets a
    CatalogCurationItem row, seeded from the item's ingestion-time default
    status. Catches every path that adds an item to a catalog — view code,
    config ingestion, Django admin, tests — not just the ones that remember
    to create the row explicitly (see ADR 0020 §3).
    """
    if action != 'post_add' or not pk_set:
        return
    from pipes.catalog.models import CatalogCurationItem, CatalogItem

    for item in CatalogItem.objects.filter(pk__in=pk_set):
        CatalogCurationItem.objects.get_or_create(
            catalog=instance, item=item, defaults={'status': item.status},
        )
