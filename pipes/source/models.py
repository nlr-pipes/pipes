
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX
from pipes.project.models import Project


class SourceBinding(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.SOURCE_BINDING

    # Generic relation to various source types
    content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Content Type'
    )
    object_id = models.PositiveIntegerField(verbose_name='Object ID')
    target = GenericForeignKey('content_type', 'object_id')

    # Associate to a project
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='source_bindings',
        verbose_name='Project'
    )
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)

    class Meta:
        verbose_name = 'Source Binding'
        verbose_name_plural = 'Source Bindings'
        db_table = 'pipes_source_bindings'
        unique_together = ('content_type', 'object_id')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['project']),
            models.Index(fields=['content_type', 'object_id']),
        ]
