from django.contrib.auth.models import User
from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


class ConfigSource(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.CONFIG_SOURCE

    name = models.CharField(verbose_name="Name", max_length=255)
    format = models.CharField(
        verbose_name="Format",
        max_length=10,
        choices=[
            ('TOML', 'TOML'),
            ('JSON', 'JSON'),
            ('YAML', 'YAML'),
        ]
    )
    data = models.TextField(verbose_name="Data", null=True, blank=True)

    # Record tracking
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
        verbose_name = "Config Source"
        verbose_name_plural = "Config Sources"
        db_table = "pipes_config_sources"
        ordering = ['-created_at']

    def __str__(self):
        return self.name + f" ({self.format})"
