from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import DatasetSchema


# class Dataset(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.DATASET
#     SCHEMA_CLASS = DatasetSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Dataset'
#         verbose_name_plural = 'Datasets'
#         db_table = 'pipes_datasets'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Dataset')

#     def __str__(self):
#         return self.id + ': ' + self.name
