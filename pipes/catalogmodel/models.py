from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models
from pydantic import ValidationError as PydanticValidationError

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import CatalogModelSchema


class CatalogModel(BaseModel):
    PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.CATALOG_MODEL

    name = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    is_public = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict)

    # Audit fields
    created_at = models.DateTimeField(verbose_name="Created At", auto_now_add=True)
    created_by = models.ForeignKey(
        "auth.User",
        verbose_name="Created By",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(verbose_name="Updated At", auto_now=True)
    updated_by = models.ForeignKey(
        "auth.User",
        verbose_name="Updated By",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Catalog Model"
        verbose_name_plural = "Catalog Models"
        db_table = "pipes_catalogmodels"
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name

    def clean(self):
        """Validate metadata against Pydantic schema"""
        super().clean()
        self._validate_metadata()

    def _validate_metadata(self):
        """Validate and normalize metadata against Pydantic schema"""
        try:
            validated_data = CatalogModelSchema(**self.metadata)
            self.metadata = validated_data.model_dump()
            # Auto-sync name from metadata
            self.name = self.metadata.get("name", f"Model {self.public_id}")
        except PydanticValidationError as e:
            raise DjangoValidationError({"metadata": str(e)})

    def save(self, *args, **kwargs):
        """Validate and normalize metadata before saving"""
        # Call full_clean() to ensure validation runs even for direct saves
        self.full_clean()
        super().save(*args, **kwargs)
