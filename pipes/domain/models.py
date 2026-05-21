from django.contrib.auth.models import User
from django.db import models


class Entity(models.Model):
    family = models.CharField(verbose_name='Family', max_length=100)
    kind = models.CharField(verbose_name='Kind', max_length=100)
    name = models.CharField(verbose_name='Name', max_length=255)
    created_at = models.DateTimeField(verbose_name='Created At', auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Entity'
        verbose_name_plural = 'Entities'
        db_table = 'pipes_domain_entity'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['family', 'kind'], name='domain_entity_family_kind_idx'),
        ]

    @property
    def current_version(self):
        versions_manager = getattr(self, 'versions', None)
        if versions_manager is None:
            return None
        return versions_manager.filter(is_current=True).first()

    def __str__(self):
        return f"{self.family}/{self.kind}: {self.name}"
