from django.contrib.auth.models import User
from django.contrib.contenttypes.fields import GenericRelation
from django.core.exceptions import ValidationError
from django.db import models
from pipes.common.helpers.storage import logo_storage, logo_upload_to
from pipes.comments.models import Comment


class CatalogItemStatus(models.TextChoices):
    CURATION_REQUIRED = 'curation_required', 'Curation Required'
    IN_CURATION = 'in_curation', 'In Curation'
    VERSION_CURATED = 'version_curated', 'Version Curated'

    @classmethod
    def get_choices(cls):
        # Passed to the field as a callable, so migrations store a reference to
        # this method instead of the list: editing statuses needs no migration.
        return cls.choices


class CatalogItem(models.Model):
    """One master Entity as it appears in one Catalog (ADR 0029 §1).

    Each row holds its own live/pending metadata copies, curation `status`
    and `approved_public` flag, so curating or approving in one catalog never
    affects another. `published_by`/`published_at` are stamped when
    `approved_public` turns True and cleared when it turns False. `entity` is
    PROTECT: a master can't be hard-deleted while any catalog holds it.
    """
    entity = models.ForeignKey(
        'domain.Entity',
        on_delete=models.PROTECT,
        related_name='catalog_items',
        verbose_name='Entity',
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    # Bumped on every full save, which every lifecycle transition makes (ADR 0029 §9).
    updated_at = models.DateTimeField(auto_now=True, verbose_name='Updated At')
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
    # Pre-approval is set when a master is submitted to a catalog, and the
    # fingerprint pins the content approved. These persist as the one exception
    # to "pre-approval is never persisted" (ADR 0023).
    pre_approved_public = models.BooleanField(default=False, verbose_name='Pre-Approved for Public')
    pre_approved_fingerprint = models.CharField(max_length=64, blank=True, default='')
    pre_approved_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Pre-Approved By',
    )
    pre_approved_at = models.DateTimeField(null=True, verbose_name='Pre-Approved At')

    catalog = models.ForeignKey(
        'Catalog',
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
        choices=CatalogItemStatus.get_choices,
        default=CatalogItemStatus.CURATION_REQUIRED,
        verbose_name='Status',
    )
    # A curator-set name for this catalog's version of the item, e.g. "2026.1" (ADR 0029 §9).
    version_name = models.CharField(max_length=100, blank=True, default='', verbose_name='Version Name')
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

    @property
    def live_logo(self):
        """The logo viewers see: this copy's logo, but only while a live copy exists."""
        return self.logo if self.has_live and self.logo else None

    # `status` is the curation state of the copy under review: the pending copy
    # when there is one, else the live copy (always Version Curated). The two
    # properties below split it for display (ADR 0029 §2).

    @property
    def display_status(self):
        """Status of the version viewers see: Version Curated while a live copy
        exists, even while an update to it is under review."""
        return CatalogItemStatus.VERSION_CURATED if self.has_live else self.status

    @property
    def pending_update_status(self):
        """Status of an update under review on top of a live copy, else None."""
        return self.status if self.has_live and self.has_pending else None

    def clean(self):
        super().clean()
        if self.group_id and self.group.catalog_id != self.catalog_id:
            raise ValidationError('Group must belong to the same catalog as the item.')

    logo = models.ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)
    pending_logo = models.ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)

    class Meta:
        verbose_name = 'Catalog Item'
        verbose_name_plural = 'Catalog Items'
        db_table = 'pipes_catalog_items'
        ordering = ['-created_at']
        unique_together = ('catalog', 'entity')

    def __str__(self):
        return str(self.entity)


class Catalog(models.Model):
    name = models.CharField(max_length=256, verbose_name='Name')
    description = models.TextField(blank=True, verbose_name='Description')
    is_public = models.BooleanField(default=False, verbose_name='Is Public')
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
    logo = models.ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)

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
    logo = models.ImageField(storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)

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

