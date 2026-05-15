
from pipes.common.validator import BaseValidator

from .schemas import CoSimulationSchema


class CoSimulationValidator(BaseValidator):
    SCHEMA_CLASS = CoSimulationSchema
