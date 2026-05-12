from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models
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


class SourceBinding(models.Model):
    # # Associate to a project
    # project = models.ForeignKey(
    #     Project,
    #     on_delete=models.CASCADE,
    #     related_name='source_bindings',
    #     verbose_name='Project'
    # )

    # Generic relation to various source types
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Content Type'
    )
    object_id = models.PositiveIntegerField(verbose_name='Object ID')
    target = GenericForeignKey('content_type', 'object_id')

    # tracking fields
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
        verbose_name = 'Source Binding'
        verbose_name_plural = 'Source Bindings'
        db_table = 'pipes_project_sources'
        unique_together = ('content_type', 'object_id')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['content_type', 'object_id']),
        ]
