from django.contrib.contenttypes.models import ContentType
from django.db.models.deletion import ProtectedError
from django.db.models.signals import pre_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.diagram.models import DiagramRecord


@receiver(post_save, sender=DiagramRecord)
def auto_create_admin_binding(sender, instance, created, **kwargs):
    if not created or not instance.created_by:
        return
    admin_role = AccessRole.objects.filter(name='Admin').first()
    if not admin_role:
        return
    ct = ContentType.objects.get_for_model(DiagramRecord)
    UserResourceBinding.objects.get_or_create(
        user=instance.created_by,
        content_type=ct,
        object_id=instance.pk,
        defaults={'role': admin_role},
    )


@receiver(pre_delete, sender=DiagramRecord)
def block_deletion_of_submitted_diagram(sender, instance, **kwargs):
    if instance.status != DiagramRecord.Status.SUBMITTED:
        return
    if instance.note is not None:
        return
    if instance.entities.exists():
        raise ProtectedError(
            f"Cannot delete DiagramRecord '{instance.name}': it is SUBMITTED and has associated entities.",
            {instance},
        )


def _write_deletion_note_on_diagrams(entity):
    note = f"All ingested entities deleted on {timezone.now().date()}"
    affected = entity.diagrams.filter(status=DiagramRecord.Status.SUBMITTED, note__isnull=True)
    for diagram in affected:
        # pre_delete fires before M2M teardown; count of 1 means this is the last entity
        if diagram.entities.count() == 1:
            diagram.note = note
            diagram.save(update_fields=['note'])


def handle_entity_pre_delete_for_diagrams(sender, instance, **kwargs):
    _write_deletion_note_on_diagrams(instance)


def create_pipeline_diagram(sender, instance, created, **kwargs):
    if not created:
        return
    if instance.kind not in ('project', 'project_run'):
        return
    if instance.anchored_diagrams.filter(view='pipeline').exists():
        return

    existing = instance.diagrams.first()
    if existing:
        existing.anchor = instance
        existing.view = 'pipeline'
        existing.save(update_fields=['anchor', 'view'])
    else:
        DiagramRecord.objects.create(
            name=f"{instance.name} — Pipeline",
            family=instance.family,
            anchor=instance,
            view='pipeline',
            created_by=instance.created_by,
        )


def _connect_entity_signal():
    from pipes.domain.models import Entity
    pre_delete.connect(
        handle_entity_pre_delete_for_diagrams,
        sender=Entity,
        dispatch_uid='diagrams.handle_entity_pre_delete_for_diagrams',
    )
    post_save.connect(
        create_pipeline_diagram,
        sender=Entity,
        dispatch_uid='diagrams.create_pipeline_diagram',
    )
