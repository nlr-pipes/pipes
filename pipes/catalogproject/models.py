from django.db import models
from django.contrib.auth.models import User

# class CatalogProject(models.Model):
#     is_active = models.BooleanField(default=True)
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Catalog Project'
#         verbose_name_plural = 'Catalog Projects'
#         db_table = 'pipes_catalogprojects'
#         ordering = ['-created_at']

#     def __str__(self):
#         return self.metadata.get('name', 'Unnamed Catalog Project')
