from pipes.base.validator import BaseValidator

from .schemas import PhaseSchema


class PhaseValidator(BaseValidator):
    SCHEMA_CLASS = PhaseSchema
