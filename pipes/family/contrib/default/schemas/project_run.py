from datetime import datetime

from pydantic import BaseModel, Field, field_validator
from pipes.family.common.utils import parse_datetime

__all__ = ["ProjectRunSchemaV1"]


class ProjectRunSchemaV1(BaseModel):
    """Project run creation schema.

    Attributes:
        name: Project run name.
        description: The description of this project run.
        assumptions: Assumptions associated with project run that differ from project.
        requirements: Requirements of the project run that differ from the project.
        scenarios: The scenarios of this project run.
        scheduled_start: Schedule project run start date in YYYY-MM-DD format.
        scheduled_end: Schedule project run end date in YYYY-MM-DD format.
    """

    name: str = Field(
        title="name",
        min_length=1,
        description="Project run name",
    )
    description: str = Field(
        title="description",
        description="the description of this project run",
        default="",
    )
    assumptions: list[str] = Field(
        title="assumptions",
        description="Assumptions associated with project run that differ from project",
        default=[],
    )
    requirements: dict = Field(
        title="requirements",
        description="Requirements of the project run that differ from the project",
        default={},
    )
    scenarios: list[str] = Field(
        title="scenarios",
        description="the scenarios of this prject run",
        default=[],
    )
    scheduled_start: datetime = Field(
        title="scheduled_start",
        description="Schedule project run start date in YYYY-MM-DD format",
    )
    scheduled_end: datetime = Field(
        title="scheduled_end",
        description="Schedule project run end date in YYYY-MM-DD format",
    )
    # models: list[str] = Field(
    #     title="models",
    #     description="Model names",
    # )
    # topology: list[ModelRelation] = Field(
    #     title="topology",
    #     default=[],
    #     description="model relations within pipeline run",
    # )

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
