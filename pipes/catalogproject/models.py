from django.db import models
from django.contrib.auth.models import User

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


# class CatalogProject(BaseModel):

#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.CATALOG_PROJECT

#     is_active = models.BooleanField(default=True)
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Catalog Project'
#         verbose_name_plural = 'Catalog Projects'
#         db_table = 'pipes_catalogprojects'
#         ordering = ['-created_at']

#     def __str__(self):
#         return self.metadata.get('name', 'Unnamed Catalog Project')
