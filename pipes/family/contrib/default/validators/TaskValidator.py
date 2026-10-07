from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.task import TaskSchema

__all__ = ['TaskValidator']


class TaskValidator(BaseValidator):
    SCHEMA_CLASS = TaskSchema
