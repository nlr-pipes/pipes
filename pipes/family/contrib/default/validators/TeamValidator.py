from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.default.schemas.team import TeamSchemaV1

__all__ = ['TeamValidator']


class TeamValidator(BaseValidator):
    SCHEMA_CLASS = TeamSchemaV1
