from django.contrib.auth.models import User
from django.db import models

from pipes.common.helpers.storage import logo_storage, logo_upload_to


class Entity(models.Model):
    family = models.CharField(verbose_name='Family', max_length=100)
    kind = models.CharField(verbose_name='Kind', max_length=100)
    name = models.CharField(verbose_name='Name', max_length=255)
    is_active = models.BooleanField(verbose_name='Is Active', default=True)
    is_public = models.BooleanField(verbose_name='Is Public', default=False)

    # Audit fields
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Updated By',
    )

    # Stored Complete mark (ADR 0037); null means the entity is not marked Complete.
    completed_at = models.DateTimeField(
        null=True, blank=True, verbose_name='Completed At',
    )
    completed_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Completed By',
    )

    class Meta:
        verbose_name = 'Entity'
        verbose_name_plural = 'Entities'
        db_table = 'pipes_domain_entities'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['family', 'kind'], name='domain_entity_family_kind_idx'),
        ]

    @property
    def current_version(self):
        return self.versions.filter(is_current=True).first()

    def __str__(self):
        return f"{self.family}/{self.kind}: {self.name}"


class EntityVersion(models.Model):
    entity = models.ForeignKey(
        Entity,
        on_delete=models.CASCADE,
        related_name='versions',
        verbose_name='Entity',
    )
    version = models.PositiveIntegerField(verbose_name='Version')
    schema_version = models.CharField(
        max_length=20, default='v1', verbose_name='Schema Version'
    )
    metadata = models.JSONField(verbose_name='Metadata', default=dict)
    # The image behind metadata['logo_url'] (catalog kinds only; ADR 0040).
    logo = models.ImageField(
        storage=logo_storage, upload_to=logo_upload_to, null=True, blank=True, max_length=255)
    is_current = models.BooleanField(default=True, verbose_name='Is Current')
    note = models.TextField(blank=True, verbose_name='Note')

    # Audit fields
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Updated By',
    )

    class Meta:
        verbose_name = 'Entity Version'
        verbose_name_plural = 'Entity Versions'
        db_table = 'pipes_domain_entity_versions'
        ordering = ['-version']
        unique_together = [('entity', 'version')]
        indexes = [
            models.Index(
                fields=['entity', 'is_current'],
                name='domain_ev_entity_current_idx',
            ),
        ]

    def __str__(self):
        return f"{self.entity} v{self.version}"


class EntityRelationship(models.Model):
    source = models.ForeignKey(
        Entity,
        on_delete=models.PROTECT,
        related_name='outgoing_relationships',
        verbose_name='Source',
    )
    target = models.ForeignKey(
        Entity,
        on_delete=models.PROTECT,
        related_name='incoming_relationships',
        verbose_name='Target',
    )
    label = models.CharField(
        max_length=100, blank=True, default='', verbose_name='Label'
    )
    metadata = models.JSONField(default=dict, blank=True, verbose_name='Metadata')

    # Audit fields
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Created At')
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )
    updated_at = models.DateTimeField(verbose_name='Updated At', auto_now=True)
    updated_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Updated By',
    )

    class Meta:
        verbose_name = 'Entity Relationship'
        verbose_name_plural = 'Entity Relationships'
        db_table = 'pipes_domain_entity_relationships'
        ordering = ['source', 'target']
        # One directed edge per (source, target) pair. label is a property of
        # the edge, not a discriminator — parallel edges between the same pair
        # are not allowed. See ADR 0005 §2.
        unique_together = [('source', 'target')]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(source=models.F('target')),
                name='domain_er_no_self_loop',
            ),
        ]
        indexes = [
            models.Index(
                fields=['source', 'label'],
                name='domain_er_source_label_idx',
            ),
            models.Index(
                fields=['target', 'label'],
                name='domain_er_target_label_idx',
            ),
        ]

    def __str__(self):
        label_str = f' [{self.label}]' if self.label else ''
        return f"{self.source} → {self.target}{label_str}"
