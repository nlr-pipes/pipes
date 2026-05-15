
from pipes.common.validator import BaseValidator

from .schemas import HandoffSchema


class HandoffValidator(BaseValidator):
    SCHEMA_CLASS = HandoffSchema
