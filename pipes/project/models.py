from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone
from pydantic import ValidationError as PydanticValidationError

from pipes.project.schemas import ProjectSchema


class Project(models.Model):
    is_active = models.BooleanField(verbose_name='Is Active', default=True)
    is_public = models.BooleanField(verbose_name='Is Public', default=False)
    metadata = models.JSONField(verbose_name='Metadata', default=dict)

    # Audit fields
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True
    )

    class Meta:
        verbose_name = 'Project'
        verbose_name_plural = 'Projects'
        db_table = 'pipes_projects'
        ordering = ['-created_at']

    def clean(self):
        '''Validate metadata against Pydantic schema'''
        super().clean()
        try:
            ProjectSchema(**self.metadata)
        except PydanticValidationError as e:
            raise ValidationError({'metadata': e.errors()})

    def save(self, *args, **kwargs):
        '''Validate and normalize metadata before saving'''
        try:
            validated_data = ProjectSchema(**self.metadata)
            self.metadata = validated_data.model_dump(mode='json')
        except PydanticValidationError as e:
            raise ValidationError({'metadata': str(e)})

        super().save(*args, **kwargs)


@receiver(pre_delete, sender=Project)
def write_deletion_note_on_source_records(sender, instance, **kwargs):
    from pipes.intake.models import IntakeRecord

    ct_project = ContentType.objects.get_for_model(Project)
    intake_records = IntakeRecord.objects.filter(
        target_content_type=ct_project,
        target_object_id=instance.pk,
    ).select_related('source_content_type')

    project_name = instance.metadata.get('name', f'project:{instance.pk}')
    note = f"Ingested project '{project_name}' deleted on {timezone.now().date()}"

    for intake in intake_records:
        source_model = intake.source_content_type.model_class()
        if not source_model or not hasattr(source_model, 'note'):
            continue

        ct_source = intake.source_content_type
        # Check if any OTHER IntakeRecord for this source still points to a live resource
        other_live_targets = IntakeRecord.objects.filter(
            source_content_type=ct_source,
            source_object_id=intake.source_object_id,
        ).exclude(
            target_content_type=ct_project,
            target_object_id=instance.pk,
        ).exists()

        if other_live_targets:
            continue  # This source has other live targets; don't write note yet

        source_model.objects.filter(pk=intake.source_object_id).update(note=note)
