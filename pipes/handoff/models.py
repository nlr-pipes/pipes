from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import HandoffSchema


# class Handoff(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.HANDOFF
#     SCHEMA_CLASS = HandoffSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Handoff'
#         verbose_name_plural = 'Handoffs'
#         db_table = 'pipes_handoffs'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Handoff')

#     def __str__(self):
#         return self.id + ': ' + self.name
