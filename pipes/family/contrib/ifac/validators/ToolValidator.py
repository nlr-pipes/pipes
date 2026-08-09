from pipes.family.common.validators import BaseValidator
from pipes.family.contrib.ifac.schemas.tool import ToolSchema


class ToolValidator(BaseValidator):
    SCHEMA_CLASS = ToolSchema
    