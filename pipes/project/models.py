from django.db import models
from django.contrib.auth.models import User

from django.core.exceptions import ValidationError
from pydantic import ValidationError as PydanticValidationError

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX
from pipes.project.schemas import ProjectSchema


class Project(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.PROJECT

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
            self.metadata = validated_data.model_dump()
        except PydanticValidationError as e:
            raise ValidationError({'metadata': str(e)})

        super().save(*args, **kwargs)
