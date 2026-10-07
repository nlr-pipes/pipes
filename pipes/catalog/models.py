from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericRelation
from django.db import models
from pipes.comments.models import Comment


class CatalogItem(models.Model):
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_items',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        related_name='catalog_items',
        verbose_name='Entity Version',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNCURATED,
        verbose_name='Status',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    note = models.TextField(blank=True, verbose_name='Note')

    class Meta:
        verbose_name = 'Catalog Item'
        verbose_name_plural = 'Catalog Items'
        db_table = 'pipes_catalog_items'
        ordering = ['-created_at']

    def __str__(self):
        return str(self.entity)


class Catalog(models.Model):
    name = models.CharField(max_length=256, verbose_name='Name')
    description = models.TextField(blank=True, verbose_name='Description')
    is_public = models.BooleanField(default=False, verbose_name='Is Public')
    items = models.ManyToManyField(
        CatalogItem,
        blank=True,
        related_name='catalogs',
        verbose_name='Items',
    )
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')

    # Cascade-delete comments when catalog is deleted
    comments = GenericRelation(Comment)

    class Meta:
        verbose_name = 'Catalog'
        verbose_name_plural = 'Catalogs'
        db_table = 'pipes_catalogs'
        ordering = ['name']

    def __str__(self):
        return self.name


class CatalogGroup(models.Model):
    catalog = models.ForeignKey(
        Catalog,
        on_delete=models.CASCADE,
        related_name='groups',
        verbose_name='Catalog',
    )
    name = models.CharField(max_length=256, verbose_name='Name')
    description = models.TextField(blank=True, verbose_name='Description')
    order = models.PositiveIntegerField(default=0, verbose_name='Order')
    items = models.ManyToManyField(
        CatalogItem,
        blank=True,
        related_name='catalog_groups',
        verbose_name='Items',
    )

    class Meta:
        verbose_name = 'Catalog Group'
        verbose_name_plural = 'Catalog Groups'
        db_table = 'pipes_catalog_groups'
        ordering = ['catalog', 'order', 'name']

    def __str__(self):
        return f"{self.catalog.name} / {self.name}"
