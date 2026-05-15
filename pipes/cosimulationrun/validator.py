

from pipes.common.validator import BaseValidator

from .schemas import CoSimulationRunSchema


class CoSimulationRunValidator(BaseValidator):
    SCHEMA_CLASS = CoSimulationRunSchema
