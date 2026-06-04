from django.db import models


class Family(models.Model):
    name         = models.CharField(max_length=100, unique=True)
    display_name = models.CharField(max_length=200, null=True, blank=True)
    validator    = models.CharField(max_length=200, null=True, blank=True)
    version      = models.CharField(max_length=50, null=True, blank=True)

    class Meta:
        verbose_name = 'Family'
        verbose_name_plural = 'Families'
        db_table = 'pipes_families'

    def __str__(self):
        return self.display_name or self.name


class FamilyKind(models.Model):
    family       = models.ForeignKey(Family, to_field='name', on_delete=models.CASCADE, related_name='kinds')
    kind         = models.CharField(max_length=100)
    label        = models.CharField(max_length=200, null=True, blank=True)
    label_plural = models.CharField(max_length=200, null=True, blank=True)
    icon         = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        unique_together = ('family', 'kind')
        verbose_name = 'Family Kind'
        verbose_name_plural = 'Family Kinds'
        db_table = 'pipes_family_kinds'

    def __str__(self):
        return f"{self.family_id} / {self.kind} ({self.label})"


# Compatibility alias — removed in a follow-up task when all callers are updated.
FamilyValidator = Family
