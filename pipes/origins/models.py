from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class OriginRecord(models.Model):
    source_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Source Content Type',
    )
    source_object_id = models.PositiveIntegerField(verbose_name='Source Object ID')
    source = GenericForeignKey('source_content_type', 'source_object_id')

    target_content_type = models.ForeignKey(
        ContentType,
        on_delete=models.CASCADE,
        related_name='+',
        verbose_name='Target Content Type',
        null=True,
        blank=True,
    )
    target_object_id = models.PositiveIntegerField(
        verbose_name='Target Object ID',
        null=True,
        blank=True,
    )
    target = GenericForeignKey('target_content_type', 'target_object_id')

    target_entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='origin_records',
        verbose_name='Target Entity',
    )

    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Origin Record'
        verbose_name_plural = 'Origin Records'
        db_table = 'pipes_origin_records'
        indexes = [
            models.Index(fields=['source_content_type', 'source_object_id']),
            models.Index(fields=['target_content_type', 'target_object_id']),
        ]

    def __str__(self):
        source = f"{self.source_content_type.model}:{self.source_object_id}"
        if self.target_entity_id:
            target = f"entity:{self.target_entity_id}"
        elif self.target_content_type_id:
            target = f"{self.target_content_type.model}:{self.target_object_id}"
        else:
            target = "none"
        return f"{source} → {target}"
