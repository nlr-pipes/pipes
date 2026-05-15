from django.db import models

from .schemas import DatasetSchema


# class Dataset(models.Model):
#     SCHEMA_CLASS = DatasetSchema

#     # Fields
#     metadata = models.JSONField(default=dict)

#     class Meta:
#         verbose_name = 'Dataset'
#         verbose_name_plural = 'Datasets'
#         db_table = 'pipes_datasets'
#         ordering = ['-created_at']

#     @property
#     def name(self):
#         return self.metadata.get('name', 'Unnamed Dataset')

#     def __str__(self):
#         return self.id + ': ' + self.name
