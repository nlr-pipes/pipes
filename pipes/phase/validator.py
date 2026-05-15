from pipes.common.validator import BaseValidator

from .schemas import PhaseSchema


class PhaseValidator(BaseValidator):
    SCHEMA_CLASS = PhaseSchema
