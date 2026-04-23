from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import ModelRunSchema


# class ModelRun(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.MODEL_RUN
#     SCHEMA_CLASS = ModelRunSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Model Run'
#         verbose_name_plural = 'Model Runs'
#         db_table = 'pipes_modelruns'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Model Run')

#     def __str__(self):
#         return self.id + ': ' + self.name
