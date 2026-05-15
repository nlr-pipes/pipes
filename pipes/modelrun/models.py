from django.db import models

from .schemas import ModelRunSchema


# class ModelRun(models.Model):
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
