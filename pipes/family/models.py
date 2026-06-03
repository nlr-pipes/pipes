from django.db import models


class FamilyValidator(models.Model):
    family = models.CharField(max_length=100, unique=True, verbose_name='Family')
    display_name = models.CharField(max_length=200, verbose_name='Display Name')
    python_path = models.CharField(max_length=500, verbose_name='Python Path')
    is_builtin = models.BooleanField(default=False, verbose_name='Is Built-in')
    version = models.CharField(max_length=50, blank=True, verbose_name='Version')
    entities = models.JSONField(default=list, blank=True, verbose_name='Entities')

    class Meta:
        verbose_name = 'Validator Entry'
        verbose_name_plural = 'Validator Entries'
        db_table = 'pipes_registry_validators'

    def __str__(self):
        return f"{self.family} ({self.display_name})"
