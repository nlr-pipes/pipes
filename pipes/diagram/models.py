from django.contrib.auth.models import User
from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


class DiagramSource(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.DIAGRAM_SOURCE

    data = models.JSONField(verbose_name='Data', default=dict)

    # Audit fields
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True
    )

    class Meta:
        verbose_name = 'Diagram Source'
        verbose_name_plural = 'Diagram Sources'
        db_table = 'pipes_diagram_sources'
        ordering = ['-created_at']


    def __init__(self, **data):
        super().__init__(**data)
