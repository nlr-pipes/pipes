from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import ModelSchema


# class Model(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.MODEL
#     SCHEMA_CLASS = ModelSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Model'
#         verbose_name_plural = 'Models'
#         db_table = 'pipes_models'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Model')

#     def __str__(self):
#         return self.id + ': ' + self.name
