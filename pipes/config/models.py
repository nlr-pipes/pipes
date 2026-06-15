from django.contrib.auth.models import User
from django.db import models


class ConfigRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        VALIDATED = 'VALIDATED', 'Validated'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    family = models.CharField(
        verbose_name='Family',
        max_length=100,
    )
    name = models.CharField(verbose_name='Name', max_length=255, unique=True)
    data = models.TextField(verbose_name='Data', null=True, blank=True)
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    format = models.CharField(
        verbose_name='Format',
        max_length=10,
        choices=[('TOML', 'TOML'), ('JSON', 'JSON'), ('YAML', 'YAML')],
    )
    is_catalog = models.BooleanField(
        verbose_name='Is Catalog',
        default=False,
    )
    anchor = models.ForeignKey(
        'domain.Entity',
        verbose_name='Anchor',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='anchored_configs',
    )
    view = models.CharField(
        verbose_name='View',
        max_length=50,
        null=True,
        blank=True,
        default=None,
    )
    entities = models.ManyToManyField(
        'domain.Entity',
        blank=True,
        verbose_name='Entities',
        related_name='configs',
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)

    # Audit fields
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        verbose_name='Created By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        verbose_name='Updated By',
        on_delete=models.PROTECT,
        related_name='+',
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = 'Config Record'
        verbose_name_plural = 'Config Records'
        db_table = 'pipes_config_records'
        ordering = ['-created_at']
        unique_together = [('anchor', 'view')]

    def __str__(self):
        return f"{self.name} ({self.format}) [{self.status}]"
