from django.contrib.contenttypes.models import ContentType
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from pipes.access.models import AccessRole, UserResourceBinding
from pipes.diagrambuilder.models import DiagramRecord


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
    from django.contrib.contenttypes.models import ContentType as CT
    from pipes.intake.models import IntakeRecord
    ct = CT.objects.get_for_model(DiagramRecord)
    if IntakeRecord.objects.filter(source_content_type=ct, source_object_id=instance.pk).exists():
        from django.db.models.deletion import ProtectedError
        raise ProtectedError(
            f"Cannot delete DiagramRecord '{instance.name}': it is SUBMITTED and has associated resources.",
            {instance}
        )
