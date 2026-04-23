from django.db import models

from pipes.base.models import BaseModel
from pipes.base.utils import BUILT_IN_PREFIX


# class Task(BaseModel):
#     PUBLIC_ID_PREFIX = BUILT_IN_PREFIX.TASK

#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Task'
#         verbose_name_plural = 'Tasks'
#         db_table = 'pipes_tasks'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Task')

#     def __str__(self):
#         return self.id + ': ' + self.name
