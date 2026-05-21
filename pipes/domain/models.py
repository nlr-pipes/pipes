from django.contrib.auth.models import User
from django.db import models


class Entity(models.Model):
    family = models.CharField(max_length=100)
    kind = models.CharField(max_length=100)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        User,
        null=True,
        on_delete=models.SET_NULL,
        related_name='+',
        verbose_name='Created By',
    )

    class Meta:
        verbose_name = 'Entity'
        verbose_name_plural = 'Entities'
        db_table = 'pipes_domain_entity'
        indexes = [
            models.Index(fields=['family', 'kind'], name='domain_entity_family_kind_idx'),
        ]

    @property
    def current_version(self):
        try:
            return self.versions.filter(is_current=True).first()
        except AttributeError:
            return None

    def __str__(self):
        return f"{self.family}/{self.kind}: {self.name}"
