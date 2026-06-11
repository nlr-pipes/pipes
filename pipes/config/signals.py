from django.contrib.contenttypes.models import ContentType
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.config.models import ConfigRecord


@receiver(post_save, sender=ConfigRecord)
def auto_create_admin_binding(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(ConfigRecord)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )


@receiver(pre_delete, sender=ConfigRecord)
def block_deletion_of_submitted_config(sender, instance, **kwargs):
    if instance.status != ConfigRecord.Status.SUBMITTED:
        return
    if instance.note is not None:
        return
    if instance.entities.exists():
        raise ProtectedError(
            f"Cannot delete ConfigRecord '{instance.name}': it is SUBMITTED and has associated entities.",
            {instance},
        )


def _write_deletion_note_on_configs(entity):
    """Write note when this is the last entity on a submitted config record."""
    note = f"All ingested entities deleted on {timezone.now().date()}"
    affected = entity.config_records.filter(status=ConfigRecord.Status.SUBMITTED, note__isnull=True)
    for config in affected:
        if config.entities.count() == 1:  # pre_delete fires before M2M teardown; count of 1 means this is the last entity
            config.note = note
            config.save(update_fields=['note'])


def _write_deletion_note_on_configs_force(entity):
    """Write note immediately to all linked submitted config records (used for project deletion)."""
    note = f"Project '{entity.name}' and all related entities deleted on {timezone.now().date()}"
    entity.config_records.filter(
        status=ConfigRecord.Status.SUBMITTED
    ).update(note=note)


def handle_entity_pre_delete_for_configs(sender, instance, **kwargs):
    if instance.kind == 'project':
        _write_deletion_note_on_configs_force(instance)
    else:
        _write_deletion_note_on_configs(instance)


def _connect_entity_signal():
    from pipes.domain.models import Entity
    pre_delete.connect(
        handle_entity_pre_delete_for_configs,
        sender=Entity,
        dispatch_uid='configs.handle_entity_pre_delete_for_configs',
    )
