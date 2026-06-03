from datetime import datetime
from typing import List, Any

from pydantic import BaseModel, Field, field_validator

from pipes.family.contrib.shared.schemas import PersonSchema
from pipes.family.contrib.utils import parse_datetime

__all__ = ["ProjectSchemaV1"]


class Assumption(BaseModel):
    name: str = Field(
        title="name",
        description="assumption name",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of assumption in string",
    )


class Requirement(BaseModel):
    name: str = Field(
        title="name",
        description="requirement name.",
    )
    value: Any = Field(
        title="value",
        description="requirement value",
    )


class Milestone(BaseModel):
    name: str = Field(
        title="name",
        description="milestone name must be unique from each other.",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of milestone in string",
    )
    date: datetime = Field(
        title="date",
        description="format YYYY-MM-DD, it must be within the date range of the project.",
    )

    @field_validator("date", mode="before")
    @classmethod
    def validate_date(cls, value):
        try:
            value = parse_datetime(value)
        except Exception as e:
            raise ValueError(f"Invalid milestone date value: {value} - reason: {e}")
        return value


class Sensitivity(BaseModel):
    name: str = Field(
        title="name",
        description="sensitivity name",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of sensitivity in string",
    )


class Scenario(BaseModel):
    name: str = Field(
        title="name",
        description="scenario name",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of scenario in string",
    )


class ProjectSchemaV1(BaseModel):
    name: str = Field(
        title="name",
        min_length=1,
        description="human-readable project name",
    )
    title: str = Field(
        title="title",
        default="",
        description="project title",
    )
    description: str = Field(
        title="description",
        default="",
        description="description of project in string",
    )
    owner: PersonSchema = Field(
        title="owner",
        description="project owner",
    )
    assumptions: List[Assumption] = Field(
        title="assumptions",
        default=[],
        description="project assumptions",
    )
    requirements: List[Requirement] = Field(
        title="requirements",
        default=[],
        description="project requirements",
    )
    scenarios: List[Scenario] = Field(
        title="scenarios",
        default=[],
        description="project scenarios",
    )
    sensitivities: List[Sensitivity] = Field(
        title="sensitivities",
        default=[],
        description="project sensitivities",
    )
    milestones: List[Milestone] = Field(
        title="milestones",
        default=[],
        description="project milestones",
    )
    scheduled_start: datetime = Field(
        title="scheduled_start",
        description="project start date, format YYYY-MM-DD",
    )
    scheduled_end: datetime = Field(
        title="scheduled_end",
        description="project end date, format YYYY-MM-DD",
    )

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
