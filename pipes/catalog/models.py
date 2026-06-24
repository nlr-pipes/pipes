from django.contrib.auth.models import User
from django.db import models


class CatalogEntry(models.Model):
    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_entries',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_entries',
        verbose_name='Entity Version',
    )
    catalog_version = models.PositiveIntegerField(verbose_name='Catalog Version')
    is_public = models.BooleanField(default=False, verbose_name='Is Public')
    published_at = models.DateTimeField(auto_now_add=True, verbose_name='Published At')
    published_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Published By',
    )
    note = models.TextField(blank=True, verbose_name='Note')

    class Meta:
        verbose_name = 'Catalog Entry'
        verbose_name_plural = 'Catalog Entries'
        db_table = 'pipes_catalog_entries'
        unique_together = [('entity', 'catalog_version')]
        ordering = ['entity', '-catalog_version']

    def __str__(self):
        return f"{self.entity} (catalog v{self.catalog_version}){' [Public]' if self.is_public else ''}"
