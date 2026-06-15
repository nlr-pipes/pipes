from datetime import datetime

from pydantic import BaseModel, Field, field_validator
from pipes.family.common.utils import parse_datetime
from pipes.family.contrib.default.schemas.model import ModelTopology

__all__ = ["ProjectRunSchemaV1"]


class ProjectRunSchemaV1(BaseModel):
    """Project run creation schema."""

    name: str = Field(title="name", min_length=1, description="Project run name")
    description: str = Field(title="description", description="the description of this project run", default="")
    assumptions: list[str] = Field(title="assumptions", description="Assumptions associated with project run that differ from project", default=[])
    requirements: dict = Field(title="requirements", description="Requirements of the project run that differ from the project", default={})
    scenarios: list[str] = Field(title="scenarios", description="the scenarios of this project run", default=[])
    scheduled_start: datetime = Field(title="scheduled_start", description="Schedule project run start date in YYYY-MM-DD format")
    scheduled_end: datetime = Field(title="scheduled_end", description="Schedule project run end date in YYYY-MM-DD format")
    topology: list[ModelTopology] = Field(title="topology", default=[], description="Directed handoff relationships between models in this project run")

    @field_validator("scheduled_start", mode="before")
    @classmethod
    def validate_scheduled_start(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_start value: {value}; Error: {e}")
        return value

    @field_validator("scheduled_end", mode="before")
    @classmethod
    def validate_scheduled_end(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid scheduled_end value: {value}; Error: {e}")
        return value
