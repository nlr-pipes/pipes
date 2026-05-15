
from pipes.common.validator import BaseValidator

from .schemas import TeamSchema


class TeamValidator(BaseValidator):
    SCHEMA_CLASS = TeamSchema

    pass
