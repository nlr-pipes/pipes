from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from pipes.comments.models import Comment


class CatalogItem(models.Model):
    """`approved_public`/`published_by`/`published_at` are global to the
    item, not per-catalog — unlike curation `status` (see
    CatalogCurationItem), an item approved for public is public regardless
    of which catalog it's viewed through. `published_by`/`published_at` are
    stamped together with `approved_public` turning True and cleared
    together with it turning False, mirroring `curated_by`/`curated_at`'s
    relationship to curation status."""
    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.CASCADE,
        related_name='catalog_items',
        verbose_name='Entity',
    )
    entity_version = models.ForeignKey(
        'domain.EntityVersion',
        on_delete=models.PROTECT,
        null=True,
        related_name='catalog_items',
        verbose_name='Entity Version',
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
    approved_public = models.BooleanField(default=False, verbose_name='Approved for Public')
    published_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Published By',
    )
    published_at = models.DateTimeField(null=True, verbose_name='Published At')

    class Status(models.TextChoices):
        CURATION_REQUIRED = 'curation_required', 'Curation Required'
        IN_CURATION = 'in_curation', 'In Curation'
        VERSION_CURATED = 'version_curated', 'Version Curated'

    # Per-catalog fields (ADR 0029). Nullable until the data migration backfills them.
    catalog = models.ForeignKey(
        'Catalog',
        null=True,
        on_delete=models.CASCADE,
        related_name='catalog_items',
        verbose_name='Catalog',
    )
    group = models.ForeignKey(
        'CatalogGroup',
        null=True,
        on_delete=models.SET_NULL,
        related_name='catalog_items',
        verbose_name='Group',
    )
    live_metadata = models.JSONField(null=True, verbose_name='Live Metadata')
    pending_metadata = models.JSONField(null=True, verbose_name='Pending Metadata')
    live_fingerprint = models.CharField(max_length=64, blank=True, default='')
    pending_fingerprint = models.CharField(max_length=64, blank=True, default='')
    dismissed_fingerprint = models.CharField(max_length=64, blank=True, default='')
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CURATION_REQUIRED,
        verbose_name='Status',
    )
    archived = models.BooleanField(default=False, verbose_name='Archived')
    archived_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Archived By',
    )
    archived_at = models.DateTimeField(null=True, verbose_name='Archived At')
    curation_started_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Curation Started By',
    )
    curation_started_at = models.DateTimeField(null=True, verbose_name='Curation Started At')
    curated_by = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name='+',
        verbose_name='Curated By',
    )
    curated_at = models.DateTimeField(null=True, verbose_name='Curated At')

    @property
    def has_live(self):
        return self.live_metadata is not None

    @property
    def has_pending(self):
        return self.pending_metadata is not None

    def clean(self):
        super().clean()
        if self.group_id and self.group.catalog_id != self.catalog_id:
            raise ValidationError('Group must belong to the same catalog as the item.')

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
    updated_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Updated By',
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Updated At')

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


class CatalogUngroupedScope(models.Model):
    catalog = models.OneToOneField(
        Catalog,
        on_delete=models.CASCADE,
        related_name='ungrouped_scope',
        verbose_name='Catalog',
    )

    class Meta:
        verbose_name = 'Catalog Ungrouped Scope'
        verbose_name_plural = 'Catalog Ungrouped Scopes'
        db_table = 'pipes_catalog_ungrouped_scopes'

    def __str__(self):
        return f"{self.catalog.name} / Ungrouped"


class CatalogCurationItem(models.Model):
    """Per-catalog curation status for a CatalogItem (see ADR 0020).

    Curation `status`/`note`/`curated_by`/`curated_at` stay per-catalog —
    curating an item in one catalog never affects its status in another
    catalog that happens to contain the same item. Public-approval state
    (`CatalogItem.approved_public`/`published_by`/`published_at`) is global,
    not per-catalog — see CatalogItem.
    """
    class Status(models.TextChoices):
        UNCURATED   = 'uncurated',   'Uncurated'
        IN_CURATION = 'in_curation', 'In Curation'
        CURATED     = 'curated',     'Curated'

    catalog = models.ForeignKey(
        Catalog,
        on_delete=models.CASCADE,
        related_name='curation_items',
        verbose_name='Catalog',
    )
    item = models.ForeignKey(
        CatalogItem,
        on_delete=models.CASCADE,
        related_name='curation_entries',
        verbose_name='Catalog Item',
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UNCURATED,
        verbose_name='Status',
    )
    note = models.TextField(blank=True, verbose_name='Note')
    curated_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Curated By',
    )
    curated_at = models.DateTimeField(null=True, verbose_name='Curated At')

    class Meta:
        verbose_name = 'Catalog Curation Item'
        verbose_name_plural = 'Catalog Curation Items'
        db_table = 'pipes_catalog_curation_items'
        unique_together = ('catalog', 'item')

    def __str__(self):
        return f"{self.catalog.name} / {self.item} ({self.status})"
