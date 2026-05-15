
from pipes.common.validator import BaseValidator

from .schemas import TaskSchema


class TaskValidator(BaseValidator):
    SCHEMA_CLASS = TaskSchema

    pass
