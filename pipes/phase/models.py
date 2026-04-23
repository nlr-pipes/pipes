from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import PhaseSchema


# class Phase(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.PHASE
#     SCHEMA_CLASS = PhaseSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Phase'
#         verbose_name_plural = 'Phases'
#         db_table = 'pipes_phases'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Phase')

#     def __str__(self):
#         return self.id + ': ' + self.name
