from django.db import models


# class Task(models.Model):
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
