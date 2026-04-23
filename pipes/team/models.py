from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX

from .schemas import TeamSchema


# class Team(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.TEAM
#     SCHEMA_CLASS = TeamSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Team'
#         verbose_name_plural = 'Teams'
#         db_table = 'pipes_teams'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Team')

#     def __str__(self):
#         return self.id + ': ' + self.name
