from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class IntakeRecord(models.Model):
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
    )
    target_object_id = models.PositiveIntegerField(verbose_name='Target Object ID')
    target = GenericForeignKey('target_content_type', 'target_object_id')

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
        verbose_name = 'Intake Record'
        verbose_name_plural = 'Intake Records'
        db_table = 'pipes_intake_records'
        unique_together = ('target_content_type', 'target_object_id')
        indexes = [
            models.Index(fields=['source_content_type', 'source_object_id']),
            models.Index(fields=['target_content_type', 'target_object_id']),
        ]

    def __str__(self):
        return f"{self.source_content_type.model}:{self.source_object_id} → {self.target_content_type.model}:{self.target_object_id}"
