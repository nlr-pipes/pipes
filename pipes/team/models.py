from django.db import models

from .schemas import TeamSchema


# class Team(models.Model):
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
