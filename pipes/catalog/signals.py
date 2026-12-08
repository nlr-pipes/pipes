from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from pipes.common.helpers.storage import delete_stored
from pipes.catalog.models import Catalog, CatalogGroup, CatalogItem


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



@receiver(post_delete, sender=Catalog)
@receiver(post_delete, sender=CatalogGroup)
def delete_logo_file(sender, instance, **kwargs):
    delete_stored(instance.logo.name if instance.logo else None)


@receiver(post_delete, sender=CatalogItem)
def delete_item_logo_files(sender, instance, **kwargs):
    for field in (instance.logo, instance.pending_logo):
        delete_stored(field.name if field else None)
