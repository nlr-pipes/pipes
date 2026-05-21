from django.contrib.auth.models import User
from django.db import models


class DiagramRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    name = models.CharField(verbose_name='Name', max_length=255)
    family = models.CharField(
        verbose_name='Family',
        max_length=100,
        default='default',
    )
    entities = models.ManyToManyField(
        'domain.Entity',
        blank=True,
        verbose_name='Entities',
        related_name='diagrams',
    )
    data = models.JSONField(verbose_name='Data', default=dict)
    layout = models.JSONField(verbose_name='Layout', default=dict, blank=True)
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)

    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.SET_NULL,
        related_name='+',
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = 'Diagram Record'
        verbose_name_plural = 'Diagram Records'
        db_table = 'pipes_diagram_records'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name} [{self.status}]"
