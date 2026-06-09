from django.contrib.auth.models import User
from django.db import models


class ConfigRecord(models.Model):

    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Draft'
        VALIDATED = 'VALIDATED', 'Validated'
        SUBMITTED = 'SUBMITTED', 'Submitted'

    name = models.CharField(verbose_name='Name', max_length=255, unique=True)
    data = models.TextField(verbose_name='Data', null=True, blank=True)
    format = models.CharField(
        verbose_name='Format',
        max_length=10,
        choices=[('TOML', 'TOML'), ('JSON', 'JSON'), ('YAML', 'YAML')],
    )
    family = models.CharField(
        verbose_name='Family',
        max_length=100,
        default='default',
    )
    status = models.CharField(
        verbose_name='Status',
        max_length=10,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    is_catalog = models.BooleanField(
        verbose_name='Is Catalog',
        default=False,
    )
    note = models.TextField(verbose_name='Note', null=True, blank=True)
    entities = models.ManyToManyField(
        'domain.Entity',
        blank=True,
        verbose_name='Entities',
        related_name='config_records',
    )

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

    def __str__(self):
        return f"{self.name} ({self.format}) [{self.status}]"
