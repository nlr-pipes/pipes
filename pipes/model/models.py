from django.db import models

from .schemas import ModelSchema


# class Model(models.Model):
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
